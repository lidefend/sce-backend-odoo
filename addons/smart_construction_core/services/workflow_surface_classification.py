# -*- coding: utf-8 -*-
"""Construction-industry workflow runtime-surface classification."""

PROFILE_SURFACE_KINDS = frozenset(
    {
        "business_document",
        "governance",
        "master_data",
        "operational_task",
        "product_configuration",
        "projection",
    }
)

BUSINESS_DOCUMENT_PROFILE_MODELS = frozenset(
    {
        "payment.request",
        "sc.settlement.order",
        "sc.expense.claim",
        "construction.contract",
        "construction.contract.expense",
        "construction.contract.income",
        "sc.payment.execution",
        "sc.receipt.income",
        "sc.invoice.registration",
        "sc.self.funding.registration",
        "sc.financing.loan",
        "sc.treasury.reconciliation",
        "sc.general.contract",
        "sc.settlement.adjustment",
        "sc.subcontract.plan",
        "sc.subcontract.request",
        "sc.safety.plan",
        "sc.safety.disclosure",
        "sc.material.purchase.request",
        "sc.equipment.plan",
        "sc.equipment.request",
        "sc.labor.plan",
        "sc.material.rental.plan",
        "sc.labor.request",
        "project.material.plan",
        "sc.subcontract.settlement",
        "sc.plan.version",
        "sc.plan.report",
        "sc.plan",
        "sc.construction.diary",
        "sc.contract.event",
        "project.project",
        "project.task",
        "sc.tax.deduction.registration",
        "sc.subcontract.register",
        "project.settlement",
        "sc.material.acceptance",
        "sc.material.inbound",
        "sc.material.outbound",
        "sc.material.rental.order",
        "sc.material.rental.settlement",
        "sc.material.settlement",
        "sc.equipment.usage",
        "sc.equipment.settlement",
        "sc.attendance.checkin",
        "sc.labor.usage",
        "sc.labor.settlement",
        "sc.material.rfq",
        "sc.output.invoice.adjustment",
        "sc.project.document",
        "tender.doc.purchase",
        "tender.guarantee",
    }
)

PROFILE_SURFACE_KIND_BY_MODEL = {
    **dict.fromkeys(BUSINESS_DOCUMENT_PROFILE_MODELS, "business_document"),
    "sc.workflow.instance": "governance",
    "sc.edition.release.snapshot": "product_configuration",
    "project.risk.action": "operational_task",
    "sc.hazard.source": "master_data",
    "sc.safety.patrol.task": "operational_task",
}
