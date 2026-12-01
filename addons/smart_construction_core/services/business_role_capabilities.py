"""Reviewed authorization bindings for existing business capability identities.

The registry remains the sole business directory. These platform-owned bindings
are never supplied by enterprise role editors or import files. A capability can
only be assigned after it declares either an exact reviewed ACL boundary or the
trusted closure of a product-owned native capability group.
"""
from .business_capability_authorization import VERSION


PROJECT_READER = 'smart_construction_core.group_sc_cap_project_read'
PROJECT_WORKSPACE_READER = 'smart_construction_core.group_sc_cap_project_workspace_read'
PROJECT_USER = 'smart_construction_core.group_sc_cap_project_user'
BUSINESS_INITIATOR = 'smart_construction_core.group_sc_cap_business_initiator'
FINANCE_READER = 'smart_construction_core.group_sc_cap_finance_read'
COST_READER = 'smart_construction_core.group_sc_cap_cost_read'
COST_USER = 'smart_construction_core.group_sc_cap_cost_user'
CONTRACT_READER = 'smart_construction_core.group_sc_cap_contract_read'
SETTLEMENT_READER = 'smart_construction_core.group_sc_cap_settlement_read'
MATERIAL_READER = 'smart_construction_core.group_sc_cap_material_read'
PURCHASE_READER = 'smart_construction_core.group_sc_cap_purchase_read'
LABOR_READER = 'smart_construction_core.group_sc_cap_labor_read'
LABOR_USER = 'smart_construction_core.group_sc_cap_labor_user'
EQUIPMENT_READER = 'smart_construction_core.group_sc_cap_equipment_read'
EQUIPMENT_USER = 'smart_construction_core.group_sc_cap_equipment_user'
QUALITY_READER = 'smart_construction_core.group_sc_cap_quality_read'
QUALITY_USER = 'smart_construction_core.group_sc_cap_quality_user'
SAFETY_READER = 'smart_construction_core.group_sc_cap_safety_read'
SAFETY_USER = 'smart_construction_core.group_sc_cap_safety_user'


def _entry(scope):
    return 'smart_construction_core.group_sc_cap_entry_scope_%s' % scope


def _group_contract(groups, operations, verification_ref):
    return {
        'version': VERSION,
        'state': 'verified',
        'composable': True,
        'operations': list(operations),
        'native_groups': list(groups),
        'dependencies': [],
        'exclusions': [],
        'sensitive': False,
        'scope_policy': 'company_and_record_rules',
        'acl_scope': 'native_group_closure',
        'verification_refs': [verification_ref],
    }


ROLE_VIEW = 'smart_construction_core.tests.test_business_role:TestBusinessRole'
ROLE_CONFIG = (
    'smart_construction_core.tests.test_business_role:'
    'TestBusinessRole.test_custom_role_package_grants_native_capability'
)

AUTHORIZATIONS = {
    'project.list.open': {
        'version': VERSION, 'state': 'verified', 'composable': True,
        'operations': ['read'], 'native_groups': [PROJECT_READER, 'smart_construction_core.group_sc_cap_entry_scope_p11'],
        'dependencies': [], 'exclusions': [], 'sensitive': False,
        'scope_policy': 'company_and_record_rules',
        'native_group_edges': {
            PROJECT_READER: ['smart_construction_core.group_sc_bridge_project_base'],
            'smart_construction_core.group_sc_bridge_project_base': ['smart_construction_core.group_sc_cap_internal_identity', 'project.group_project_stages'],
            'project.group_project_stages': [],
            'smart_construction_core.group_sc_cap_internal_identity': ['base.group_user'],
            'smart_construction_core.group_sc_cap_entry_scope_p11': ['smart_construction_core.group_sc_entry_p11'],
            'smart_construction_core.group_sc_entry_p11': [],
        },
        # Incremental business ACLs beyond the native internal-user identity.
        'native_model_access': {
            'project.project': ['read'],
            'project.project.stage': ['read'],
            'project.dictionary': ['read'],
        },
        'verification_refs': ['smart_construction_core.tests.test_business_role:TestBusinessRole'],
    },
}


def _register(key, groups, operations, verification_ref=ROLE_VIEW):
    AUTHORIZATIONS[key] = _group_contract(groups, operations, verification_ref)


for _key, _groups in {
    'project.board.open': [PROJECT_READER, _entry('p01')],
    'project.dashboard.enter': [PROJECT_READER, _entry('p03')],
    'project.lifecycle.open': [PROJECT_READER, _entry('p03')],
    'project.task.list': [PROJECT_WORKSPACE_READER, _entry('p03')],
    'project.task.board': [PROJECT_WORKSPACE_READER, _entry('p01')],
    'project.document.open': [PROJECT_WORKSPACE_READER, _entry('p01')],
    'project.risk.list': [PROJECT_WORKSPACE_READER, _entry('p01')],
    'project.weekly_report.open': [PROJECT_READER, _entry('p01')],
    'construction.plan.manage': [PROJECT_USER, _entry('p05')],
    'construction.plan.report': [PROJECT_USER, _entry('p05')],
    'construction.diary.open': [PROJECT_USER, _entry('p11')],
    'finance.payment_request.list': [FINANCE_READER, _entry('p02')],
    'finance.ledger.payment': [FINANCE_READER, _entry('p02')],
    'finance.ledger.treasury': [FINANCE_READER, _entry('p04')],
    'finance.settlement.order': [SETTLEMENT_READER, _entry('p06')],
    'finance.invoice.list': [FINANCE_READER, _entry('p02')],
    'finance.plan.funding': [FINANCE_READER, _entry('p04')],
    'finance.metrics.operating': [FINANCE_READER, _entry('p05')],
    'finance.exception.monitor': [FINANCE_READER, _entry('p04')],
    'cost.ledger.open': [COST_READER, _entry('p05')],
    'cost.profit.compare': [COST_READER, _entry('p05')],
    'contract.income.track': [CONTRACT_READER, _entry('p08')],
    'contract.expense.track': [CONTRACT_READER, _entry('p08')],
    'material.catalog.open': [MATERIAL_READER, _entry('p09')],
    'material.procurement.list': [PURCHASE_READER, _entry('p09')],
    'labor.request.list': [LABOR_READER, _entry('p01')],
    'labor.attendance.list': [LABOR_READER, _entry('p01')],
    'labor.settlement.list': [LABOR_READER, _entry('p10')],
    'equipment.request.list': [EQUIPMENT_READER, _entry('p01')],
    'equipment.usage.list': [EQUIPMENT_READER, _entry('p01')],
    'equipment.settlement.list': [EQUIPMENT_READER, _entry('p01')],
    'quality.issue.list': [QUALITY_READER, _entry('p03')],
    'safety.issue.list': [SAFETY_READER, _entry('p01')],
}.items():
    _register(_key, _groups, ['read'])


for _key, _groups, _dependency in (
    ('project.initiation.enter', [BUSINESS_INITIATOR, _entry('p03')], 'project.list.open'),
    ('project.structure.manage', [PROJECT_USER, _entry('p03')], 'project.list.open'),
    ('project.execution.advance', [PROJECT_USER, _entry('p03')], 'project.list.open'),
    ('cost.budget.manage', [COST_USER, _entry('p14')], 'cost.ledger.open'),
    ('cost.boq.manage', [COST_USER, _entry('p05')], 'cost.ledger.open'),
    ('cost.progress.report', [COST_USER, _entry('p05')], 'cost.ledger.open'),
    ('labor.plan.manage', [LABOR_USER, _entry('p01')], 'labor.request.list'),
    ('equipment.plan.manage', [EQUIPMENT_USER, _entry('p01')], 'equipment.request.list'),
    ('quality.rectification.list', [QUALITY_USER, _entry('p03')], 'quality.issue.list'),
    ('quality.recheck.list', [QUALITY_USER, _entry('p03')], 'quality.issue.list'),
    ('safety.rectification.list', [SAFETY_USER, _entry('p01')], 'safety.issue.list'),
    ('safety.recheck.list', [SAFETY_USER, _entry('p01')], 'safety.issue.list'),
):
    _register(_key, _groups, ['read', 'create', 'write'])
    AUTHORIZATIONS[_key]['dependencies'] = [_dependency]


del _key, _groups, _dependency
