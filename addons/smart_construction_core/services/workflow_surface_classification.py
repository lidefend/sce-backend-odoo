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
        "sc.settlement.adjustment",
        "project.project",
        "sc.material.rental.settlement",
        "sc.output.invoice.adjustment",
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
