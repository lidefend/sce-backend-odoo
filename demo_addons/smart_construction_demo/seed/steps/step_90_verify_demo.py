# -*- coding: utf-8 -*-
from odoo import api, fields
from odoo.exceptions import AccessDenied, AccessError, UserError

from ..registry import SeedStep, register
from ...hooks import (
    DEMO_ADMIN_LOGIN,
    DEMO_COMPANY_SECOND_MEMBER_LOGINS,
    DEMO_COMPANY_SECOND_NAME,
    DEMO_PRINCIPAL_LOGINS,
    DEMO_USER_PASSWORD,
    demo_admin_record,
    demo_user_records,
)


PROJECT_INIT_CODE = "DEMO-PJ-INIT"
PROJECT_TENDER_CODE = "DEMO-PJ-TENDER"
PROJECT_EXEC_CODE = "DEMO-PJ-EXEC"
STAGE_PROJECT_CODES = [
    "DEMO-PJ-STAGE-DRAFT",
    "DEMO-PJ-STAGE-RUN",
    "DEMO-PJ-STAGE-PAUSE",
    "DEMO-PJ-STAGE-CLOSING",
    "DEMO-PJ-STAGE-DONE",
    "DEMO-PJ-STAGE-WARRANTY",
    "DEMO-PJ-STAGE-CLOSED",
]
WARN_PROJECT_CODES = {
    "DEMO-PJ-INIT",
    "DEMO-PJ-TENDER",
}

# 与 payment.request._check_project_lifecycle 一致：这些终态项目不允许再新增
# 提交/审批中的付款申请，演示数据的自检必须遵循同一产品规则。
TERMINAL_PROJECT_LIFECYCLES = ("warranty", "closed")
DEMO_COMPANY_NAME = "四川智汇某某建设集团有限公司"
ALL_DEMO_PROJECT_CODES = [
    "DEMO-PJ-INIT",
    "DEMO-PJ-TENDER",
    "DEMO-PJ-EXEC",
] + STAGE_PROJECT_CODES
RATIO_TARGETS = [0.0, 0.7, 0.95, 1.0]


def _verify_full_product_principal(payment):
    """Check the same company isolation for the early and final sample."""
    env = payment.env
    main = env.ref("base.main_company")
    other = env.ref("smart_construction_demo.demo_company_second")
    if payment.company_id != main or payment.project_id.company_id != main or main == other:
        raise UserError("Incorrect demo payment company or project.")
    full_group = env.ref("smart_construction_core.group_sc_business_full")
    users = env["res.users"].sudo()
    result = {}
    for login, seat in (("wutao", "user_wutao_full_product"), ("demo_full", "user_demo_full")):
        principal = users.search([("login", "=", login)])
        if len(principal) != 1 or principal != env.ref("smart_construction_demo." + seat):
            raise UserError("Demo principal must resolve uniquely: " + login)
        if principal.share or not principal.active or not (main | other) <= principal.company_ids:
            raise UserError("Demo payment principal missing company membership: " + login)
        if login == "wutao" and full_group not in principal.groups_id:
            raise UserError("wutao must carry the business-full permission aggregate.")
        result[login] = {}
        for label, company in (("main", main), ("second", other)):
            context = dict(env.context, allowed_company_ids=company.ids)
            acting = api.Environment(env.cr, principal.id, context, su=False)
            facts = result[login][label] = {}
            for row in (payment, payment.project_id):
                try:
                    visible = bool(acting[row._name].search_count([("id", "=", row.id)]))
                except AccessError as exc:
                    if (company != other or str(exc) != "PLATFORM_COMPANY_NOT_AUTHORIZED"
                            or company.id in acting.user._sc_authorized_company_ids()):
                        raise
                    facts[row._name] = "platform_denied"
                    continue
                if visible != (company == main):
                    raise UserError("Demo visibility mismatch: %s/%s/%s" % (login, label, row._name))
                facts[row._name] = "visible" if visible else "not_visible"
    return result


def _verify_payment_request_floorplan_fixture(env):
    owned = env.ref(
        "smart_construction_demo.payment_request_floorplan_demo_record",
        raise_if_not_found=False,
    )
    records = owned if owned and owned._name == "payment.request" else env["payment.request"].browse()
    if len(records) != 1:
        raise UserError("Floorplan payment fixture must resolve to exactly one record.")
    _verify_full_product_principal(records)
    if records.state != "draft" or not records.contract_id or records.amount <= 0:
        raise UserError("Floorplan payment fixture must be a contract-backed positive draft request.")


def _get_project(env, code):
    return env["project.project"].sudo().search([("project_code", "=", code)], limit=1)


def _get_showroom_projects(env):
    Project = env["project.project"].sudo()
    domain = [
        "|",
        ("name", "ilike", "展厅-"),
        ("project_code", "ilike", "DEMO-"),
    ]
    return Project.search(domain)


def _verify_company_identity(env):
    company = env.ref("base.main_company")
    if company.name != DEMO_COMPANY_NAME or company.partner_id.name != DEMO_COMPANY_NAME:
        raise UserError("Demo company identity must be %s." % DEMO_COMPANY_NAME)


def _verify_company_secondary(env):
    """The demo group must publish exactly one, registered second company."""
    Company = env["res.company"].sudo()
    matches = Company.search([("name", "=", DEMO_COMPANY_SECOND_NAME)])
    if len(matches) != 1:
        raise UserError(
            "Demo second company must resolve exactly once: %s" % DEMO_COMPANY_SECOND_NAME
        )
    company = matches
    xmlid = env.ref("smart_construction_demo.demo_company_second", raise_if_not_found=False)
    if not xmlid or xmlid._name != "res.company" or xmlid.id != company.id:
        raise UserError("Demo second company must carry its stable XMLID.")
    if company.parent_id != env.ref("base.main_company"):
        raise UserError("Demo second company must be a subsidiary of the main company.")
    if company.currency_id.name != "CNY":
        raise UserError("Demo second company must use CNY.")
    registration = env["sc.tenant.company.registration"].sudo().search([
        ("company_id", "=", company.id),
        ("data_purpose", "=", "demo"),
        ("active", "=", True),
    ])
    if len(registration) != 1:
        raise UserError("Demo second company must own one active demo data-space registration.")
    Users = env["res.users"].sudo().with_context(active_test=False)
    for login in DEMO_COMPANY_SECOND_MEMBER_LOGINS:
        user = Users.search([("login", "=", login)], limit=1)
        if not user or not user.active or user.share or company not in user.company_ids:
            raise UserError("Demo second-company member missing: %s" % login)


def _check_user_credential(env, user):
    """Check the password as the target user, not as the seed principal.

    ``res.users._check_credentials`` reads ``self.env.user`` rather than the
    record it is called on. The seed environment runs as ``__system__``, so
    calling it on a browsed record would re-check the seed user and make every
    demo identity look broken.
    """
    user_env = api.Environment(env.cr, user.id, dict(env.context))
    user_env.user._check_credentials(DEMO_USER_PASSWORD, {"interactive": False})


def _verify_demo_credentials(env):
    users = demo_user_records(env)
    if not users:
        raise UserError("Every seeded demo user must carry the showcase password.")
    logins = {user.login for user in users}
    missing = [login for login in DEMO_PRINCIPAL_LOGINS if login not in logins]
    if missing:
        raise UserError("Demo principal missing: %s" % ", ".join(missing))
    for user in users:
        if user.login in DEMO_PRINCIPAL_LOGINS and (not user.active or user.share):
            raise UserError("Demo principal must be an active internal user: %s" % user.login)
        try:
            _check_user_credential(env, user)
        except AccessDenied as error:
            raise UserError("Demo authentication failed for %s." % user.login) from error


def _verify_demo_admin_credential(env):
    """Prove the published admin login carries the showcase password.

    ``admin`` is ``base.user_admin``, not a demo-module record, so the principal
    loop in ``_verify_demo_credentials`` can never reach it. Without this check a
    rebuild could publish a demo whose admin still carries the bootstrap
    password while the seed reports a complete chain.
    """
    admin = demo_admin_record(env)
    if admin is None:
        raise UserError("Demo admin login missing: %s" % DEMO_ADMIN_LOGIN)
    if not admin.active or admin.share:
        raise UserError(
            "Demo admin login must be an active internal user: %s" % DEMO_ADMIN_LOGIN)
    try:
        _check_user_credential(env, admin)
    except AccessDenied as error:
        raise UserError("Demo authentication failed for %s." % DEMO_ADMIN_LOGIN) from error


def _verify_demo_full_my_work(env):
    Users = env["res.users"].sudo()
    demo_full = Users.search([("login", "=", "demo_full")], limit=1)
    if not demo_full:
        raise UserError("demo_full missing for my_work verification.")

    partner = demo_full.partner_id
    Project = env["project.project"].sudo()
    Task = env["project.task"].sudo()
    Activity = env["mail.activity"].sudo()
    Message = env["mail.message"].sudo()
    Followers = env["mail.followers"].sudo()

    project_count = Project.search_count([("doc_manager_id", "=", demo_full.id)]) if "doc_manager_id" in Project._fields else 0
    task_count = Task.search_count([("user_ids", "in", demo_full.id)]) if "user_ids" in Task._fields else 0
    activity_count = Activity.search_count([("user_id", "=", demo_full.id)])
    mention_count = Message.search_count([("partner_ids", "in", partner.id)]) if partner else 0
    follow_count = Followers.search_count([("partner_id", "=", partner.id)]) if partner else 0

    if project_count <= 0:
        raise UserError("demo_full my_work verification failed: no responsible demo projects.")
    if task_count <= 0:
        raise UserError("demo_full my_work verification failed: no assigned demo tasks.")
    if activity_count <= 0:
        raise UserError("demo_full my_work verification failed: no assigned activities.")
    if mention_count <= 0:
        raise UserError("demo_full my_work verification failed: no mentions.")
    if follow_count <= 0:
        raise UserError("demo_full my_work verification failed: no follows.")


def _collect_missing(env, project):
    missing = []
    if not project.partner_id:
        missing.append("customer")
    if not project.manager_id:
        missing.append("pm")

    Tender = env["tender.bid"].sudo()
    Contract = env["construction.contract"].sudo()
    if (Tender.search_count([("project_id", "=", project.id)]) +
            Contract.search_count([("project_id", "=", project.id)])) == 0:
        missing.append("contract_or_tender")

    Boq = env["project.boq.line"].sudo()
    Work = env["construction.work.breakdown"].sudo()
    Scope = env["construction.execution.scope"].sudo()
    if Boq.search_count([("project_id", "=", project.id)]) == 0:
        missing.append("boq")
    if Boq.search_count([("project_id", "=", project.id), ("work_id", "!=", False)]) > 0:
        missing.append("boq_has_wbs")
    if Boq.search_count([("project_id", "=", project.id), ("version_id", "=", False)]) > 0:
        missing.append("boq_without_version")
    work_count = Work.search_count([("project_id", "=", project.id)])
    if work_count == 0:
        missing.append("wbs")
    elif work_count < 3:
        missing.append("wbs_lt_3")
    if Scope.search_count([("project_id", "=", project.id), ("active", "=", True)]) == 0:
        missing.append("execution_scope")

    Document = env["sc.project.document"].sudo()
    if Document.search_count([("project_id", "=", project.id)]) == 0:
        missing.append("documents")

    return missing


def run(env):
    _verify_company_identity(env)
    _verify_company_secondary(env)
    _verify_demo_credentials(env)
    _verify_demo_admin_credential(env)
    init_project = _get_project(env, PROJECT_INIT_CODE)
    tender_project = _get_project(env, PROJECT_TENDER_CODE)
    exec_project = _get_project(env, PROJECT_EXEC_CODE)

    missing = [code for code, rec in [
        (PROJECT_INIT_CODE, init_project),
        (PROJECT_TENDER_CODE, tender_project),
        (PROJECT_EXEC_CODE, exec_project),
    ] if not rec]
    if missing:
        raise UserError(f"Demo projects missing: {missing}")

    showroom_projects = _get_showroom_projects(env)
    if showroom_projects:
        incomplete = []
        for project in showroom_projects:
            missing_items = _collect_missing(env, project)
            if missing_items:
                incomplete.append((project, missing_items))
                project.write({"sc_project_showcase": True, "sc_project_showcase_ready": False})
            else:
                project.write({"sc_project_showcase": True, "sc_project_showcase_ready": True})
        if incomplete:
            lines = [
                f"- {p.project_code or p.name}: {p.name} -> {', '.join(items)}"
                for p, items in incomplete
            ]
            raise UserError(
                "Showroom projects incomplete:\n"
                f"showroom={len(showroom_projects)} complete={len(showroom_projects) - len(incomplete)}\n"
                + "\n".join(lines)
            )

    Tender = env["tender.bid"].sudo()
    if Tender.search_count([("project_id", "=", tender_project.id)]) < 2:
        raise UserError("Demo tenders missing or insufficient for tender project.")

    Contract = env["construction.contract"].sudo()
    if Contract.search_count([("project_id", "=", exec_project.id)]) < 2:
        raise UserError("Demo contracts missing or insufficient for exec project.")

    Budget = env["project.budget"].sudo()
    if Budget.search_count([("project_id", "=", exec_project.id)]) < 1:
        raise UserError("Demo budget missing for exec project.")

    CostLedger = env["project.cost.ledger"].sudo()
    if CostLedger.search_count([("project_id", "=", exec_project.id)]) < 1:
        raise UserError("Demo cost ledger missing for exec project.")

    Progress = env["project.progress.entry"].sudo()
    if Progress.search_count([("project_id", "=", exec_project.id)]) < 1:
        raise UserError("Demo progress entries missing for exec project.")

    Document = env["sc.project.document"].sudo()
    if Document.search_count([("project_id", "=", exec_project.id)]) < 5:
        raise UserError("Demo project documents missing for exec project.")

    Boq = env["project.boq.line"].sudo()
    if Boq.search_count([("project_id", "=", exec_project.id)]) < 2:
        raise UserError("Demo BOQ entries missing for exec project.")

    Tender = env["tender.bid"].sudo()
    Contract = env["construction.contract"].sudo()
    Budget = env["project.budget"].sudo()
    CostLedger = env["project.cost.ledger"].sudo()
    Progress = env["project.progress.entry"].sudo()
    Document = env["sc.project.document"].sudo()
    Settlement = env["sc.settlement.order"].sudo()
    Payment = env["payment.request"].sudo()
    PurchaseLine = env["purchase.order.line"].sudo()
    Project = env["project.project"].sudo()
    for code in STAGE_PROJECT_CODES:
        project = _get_project(env, code)
        if not project:
            raise UserError(f"Stage demo project missing: {code}")
        if Tender.search_count([("project_id", "=", project.id)]) < 1:
            raise UserError(f"Stage project missing tender: {project.display_name}")
        if Contract.search_count([("project_id", "=", project.id)]) < 1:
            raise UserError(f"Stage project missing contract: {project.display_name}")
        if Budget.search_count([("project_id", "=", project.id)]) < 1:
            raise UserError(f"Stage project missing budget: {project.display_name}")
        if Boq.search_count([("project_id", "=", project.id)]) < 1:
            raise UserError(f"Stage project missing BOQ: {project.display_name}")
        if CostLedger.search_count([("project_id", "=", project.id)]) < 1:
            raise UserError(f"Stage project missing cost ledger: {project.display_name}")
        if Progress.search_count([("project_id", "=", project.id)]) < 1:
            raise UserError(f"Stage project missing progress: {project.display_name}")
        if Document.search_count([("project_id", "=", project.id)]) < 1:
            raise UserError(f"Stage project missing documents: {project.display_name}")
        if Settlement.search_count([("project_id", "=", project.id)]) < 1:
            raise UserError(f"Stage project missing settlement: {project.display_name}")
        if project.lifecycle_state in TERMINAL_PROJECT_LIFECYCLES:
            # 产品在保修/关闭项目上禁止提交或审批付款申请
            # （payment.request._check_project_lifecycle → P0_PROJECT_TERMINAL_BLOCKED）。
            # 演示项目与真实项目走同一状态机，终态样本因此只断言业务事实可办，
            # 并反向断言没有卡在审批中的付款申请，而不是要求一份产品无法产生的付款事实。
            in_flight = Payment.search_count(
                [
                    ("project_id", "=", project.id),
                    ("state", "in", ("submit", "approve", "approved")),
                ]
            )
            if in_flight:
                raise UserError(
                    f"Terminal project has in-flight payment: {project.display_name}"
                )
        else:
            if Payment.search_count([("project_id", "=", project.id), ("type", "=", "pay")]) < 1:
                raise UserError(f"Stage project missing payment: {project.display_name}")
            if Payment.search_count([("project_id", "=", project.id), ("type", "=", "receive")]) < 1:
                raise UserError(f"Stage project missing receive: {project.display_name}")
        settlement = Settlement.search([("project_id", "=", project.id)], limit=1)
        if not settlement.purchase_order_ids:
            raise UserError(f"Stage project missing purchase order: {project.display_name}")
        if not settlement.invoice_ref:
            raise UserError(f"Stage project missing invoice ref: {project.display_name}")
        if settlement.invoice_amount is None:
            raise UserError(f"Stage project missing invoice amount: {project.display_name}")
        po_amount = sum(
            PurchaseLine.search([("order_id", "in", settlement.purchase_order_ids.ids)]).mapped(
                lambda l: (l.product_qty or 0.0) * (l.price_unit or 0.0)
            )
        )
        if abs((settlement.amount_total or 0.0) - po_amount) > 0.01:
            raise UserError(f"Stage project PO amount mismatch: {project.display_name}")

    ratio_samples = []
    for code in ALL_DEMO_PROJECT_CODES:
        project = _get_project(env, code)
        if not project:
            continue
        settlement = Settlement.search([("project_id", "=", project.id)], limit=1)
        total = settlement.amount_total or sum(settlement.line_ids.mapped("amount")) or 0.0
        if total <= 0.0:
            continue
        ratio = round((settlement.invoice_amount or 0.0) / total, 2)
        ratio_samples.append(ratio)

    for target in RATIO_TARGETS:
        if not any(abs(r - target) <= 0.02 for r in ratio_samples):
            raise UserError(f"Missing invoice ratio sample: {target}")

    demo_projects = Project.search([("project_code", "in", ALL_DEMO_PROJECT_CODES)])
    if demo_projects:
        warn_count = len(demo_projects.filtered(lambda p: p.project_code in WARN_PROJECT_CODES))
        warn_ratio = warn_count / len(demo_projects)
        if warn_ratio < 0.15 or warn_ratio > 0.25:
            raise UserError(f"Warn ratio out of range: {warn_ratio:.2f}")

    from odoo.addons.smart_core.security import data_space_provisioning as provisioning
    provisioning.assert_data_space_identities_enrolled(env, purpose="demo")
    _verify_payment_request_floorplan_fixture(env)
    _verify_demo_full_my_work(env)

    stage_xmlids = [
        "smart_construction_core.project_stage_planning",
        "smart_construction_core.project_stage_running",
        "smart_construction_core.project_stage_paused",
        "smart_construction_core.project_stage_closing",
        "smart_construction_core.project_stage_closed",
        "smart_construction_core.project_stage_warranty",
        "smart_construction_core.project_stage_archived",
    ]
    for xmlid in stage_xmlids:
        if not env.ref(xmlid, raise_if_not_found=False):
            raise UserError(f"Project stage missing: {xmlid}")

    lifecycle_samples = {
        "draft": ["DEMO-PJ-INIT", "DEMO-PJ-TENDER", "DEMO-PJ-STAGE-DRAFT"],
        "in_progress": ["DEMO-PJ-EXEC", "DEMO-PJ-STAGE-RUN"],
        "paused": ["DEMO-PJ-STAGE-PAUSE"],
        "closing": ["DEMO-PJ-STAGE-CLOSING"],
        "done": ["DEMO-PJ-STAGE-DONE"],
        "warranty": ["DEMO-PJ-STAGE-WARRANTY"],
        "closed": ["DEMO-PJ-STAGE-CLOSED"],
    }
    for lifecycle_state, codes in lifecycle_samples.items():
        count = env["project.project"].sudo().search_count(
            [
                ("project_code", "in", codes),
                ("lifecycle_state", "=", lifecycle_state),
            ]
        )
        if count < 1:
            raise UserError(f"Demo projects missing lifecycle sample: {lifecycle_state}")

    ICP = env["ir.config_parameter"].sudo()
    ICP.set_param("sc.seed.demo.verify", fields.Datetime.now().isoformat())


register(
    SeedStep(
        name="demo_90_verify",
        description="Verify full-product acceptance principal and demo data completeness.",
        run=run,
    )
)
