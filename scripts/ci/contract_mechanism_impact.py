#!/usr/bin/env python3
"""Separate mechanism changes from facts and presentation; never claim tests ran."""
from __future__ import annotations

import argparse
import ast
from collections import Counter
import csv
import io
import fnmatch
import hashlib
import os
from functools import lru_cache
import json
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import sys
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from scripts.test.product_fact_scope_transport import encode_scope

POLICY = 'config/ci/contract_mechanism_impact_v1.json'
SHA = re.compile(r'^[0-9a-f]{40}$')
NATIVE_MODELS = {'ir.ui.view', 'ir.ui.menu', 'ir.actions.act_window', 'ir.actions.act_window.view', 'ir.actions.server',
                 'ui.business.config.contract', 'ir.model.access', 'ir.rule', 'res.groups', 'sc.dictionary',
                 'sc.approval.scope', 'sc.approval.policy', 'sc.approval.step'}
CONFIG_MODULE = 'smart_construction_core'
CONFIG_TEST_PATH = (
    f'addons/{CONFIG_MODULE}/tests/'
    'test_scenario_direct_entry_initialization.py'
)
CONFIG_TEST_CLASS = 'TestScenarioDirectInitialization'
CONFIG_TEST_METHOD = 'test_installed_database_facts_match_contract'
CONFIG_TEST_SELECTOR = f'*/{CONFIG_MODULE}:{CONFIG_TEST_CLASS}.{CONFIG_TEST_METHOD}'
CONFIG_TARGET = 'verify.product.fact_closure.orm'
PRODUCT_FACT_CLOSURE_REASON = 'product_fact_installation_and_contract_reconciliation'
CONFIGURATION_PATH = re.compile(
    rf'addons/{CONFIG_MODULE}/(?:views|data|security|wizard)/.+\.(?:xml|json|csv)'
)
INITIALIZATION_PATHS = frozenset({
    f'addons/{CONFIG_MODULE}/data/menu_config_runtime_params.xml',
    f'addons/{CONFIG_MODULE}/data/product_scenario_seed.xml',
    f'addons/{CONFIG_MODULE}/data/product_policy_menu_sync.xml',
})
INITIALIZATION_FUNCTIONS = {
    'sc.approval.policy': {
        'sync_all_tier_definitions': 0,
    },
    'ir.config_parameter': {
        'set_param': 2,
    },
    'ir.ui.menu': {
        'write': ('search', 'literal'),
    },
    'ir.model.data': {
        'write': ('search', 'literal'),
    },
    'sc.product.scenario': {
        'initialize_navigation_entry_exemptions': 1,
        'import_scenario_product_surface': 1,
        'initialize_external_navigation_centers': 1,
        'validate_handling_admission': 0,
    },
    'sc.product.policy': {
        'sync_construction_menu_product_policies': 1,
        'protect_product_menu_records': 0,
    },
}
RELATIONAL_FIELDS = {"Many2one", "One2many", "Many2many"}
FIELD_CONTRACT_TYPES = {
    "Binary": "binary",
    "Boolean": "boolean",
    "Char": "char",
    "Date": "date",
    "Datetime": "datetime",
    "Float": "float",
    "Html": "html",
    "Image": "image",
    "Integer": "integer",
    "Json": "json",
    "Many2many": "many2many",
    "Many2one": "many2one",
    "Many2oneReference": "many2one_reference",
    "Monetary": "monetary",
    "One2many": "one2many",
    "Reference": "reference",
    "Selection": "selection",
    "Text": "text",
}
FIELD_STATIC_KWARGS = {
    "column1",
    "column2",
    "comodel_name",
    "company_dependent",
    "compute",
    "copy",
    "currency_field",
    "domain",
    "groups",
    "help",
    "index",
    "inverse_name",
    "inverse",
    "ondelete",
    "readonly",
    "relation",
    "related",
    "required",
    "sc_ui_usage",
    "selection",
    "store",
    "string",
    "tracking",
}
FIELD_UNRESOLVED_KWARGS = {
    "default",
}
FIELD_KEYWORD_DEFAULTS = {
    "company_dependent": False,
    "index": False,
    "readonly": False,
    "required": False,
    "store": True,
    "tracking": False,
}
LOCAL_TEST_RECEIPT = re.compile(r'^\[local\.test\] receipt=(.+)$', re.M)
FIELD_POSITIONAL_ARGS = {
    "Binary": {0: "string"},
    "Boolean": {0: "string"},
    "Char": {0: "string"},
    "Date": {0: "string"},
    "Datetime": {0: "string"},
    "Float": {0: "string"},
    "Html": {0: "string"},
    "Image": {0: "string"},
    "Integer": {0: "string"},
    "Json": {0: "string"},
    "Many2many": {
        0: "comodel_name",
        1: "relation",
        2: "column1",
        3: "column2",
        4: "string",
    },
    "Many2one": {0: "comodel_name", 1: "string"},
    "Monetary": {0: "string"},
    "One2many": {0: "comodel_name", 1: "inverse_name", 2: "string"},
    "Reference": {0: "string"},
    "Selection": {0: "selection", 1: "string"},
    "Text": {0: "string"},
}


def _method_delta(path, *, root, base, head, candidate_only_fields=()):
    """Keep known method edits even when other declarations need conservative checks."""
    if not SHA.fullmatch(base or ''):
        return set(), True

    def methods(text):
        tree = ast.parse(text)
        methods_by_owner = {}
        imports = []
        for owner in [tree, *(cls for cls in tree.body if isinstance(cls, ast.ClassDef))]:
            declarations = []
            for node in owner.body:
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    methods_by_owner[getattr(owner, 'name', ''), node.name] = ast.dump(node)
                    continue
                if (path == CONFIG_TEST_PATH and owner is tree
                        and isinstance(node, (ast.Import, ast.ImportFrom))
                        and getattr(node, 'module', None) != '__future__'
                        and all(alias.name != '*' for alias in node.names)):
                    imports.append(ast.dump(node))
                    continue
                if (
                    isinstance(node, ast.Assign)
                    and len(node.targets) == 1
                    and isinstance(node.targets[0], ast.Name)
                    and node.targets[0].id in candidate_only_fields
                ):
                    continue
                declarations.append(node)
            owner.body = declarations
        return methods_by_owner, ast.dump(tree), imports

    try:
        before, old_declarations, old_imports = methods(_git(root, 'show', f'{base}:{path}'))
        after, declarations, imports = methods(
            (root / path).read_text() if head == 'WORKTREE' else _git(root, 'show', f'{head}:{path}')
        )
    except (OSError, SyntaxError, ValueError, subprocess.CalledProcessError):
        return set(), True
    changed = {key[1] for key in before.keys() | after.keys() if before.get(key) != after.get(key)}
    # An added test import alongside a method edit does not itself select native
    # analysis. Removed, replaced or reordered imports retain the fallback.
    remaining = iter(imports)
    uncertain = old_declarations != declarations or (
        old_imports != imports and (not changed or not all(item in remaining for item in old_imports))
    )
    return changed, uncertain


def _changed_methods(path, **kwargs):
    """Product models retain their existing conservative declaration fallback."""
    changed, uncertain = _method_delta(path, **kwargs)
    return None if uncertain else changed


def _business_regressions(paths, configuration, *, root, base, head, changed_tests=None):
    """Select companion checks independently of the installed-fact selector."""
    names = {PurePosixPath(path).name for path in paths
             if '/tests/' not in path and path.startswith(('addons/smart_construction_core/',
                                                          'addons/smart_construction_scene/',
                                                          'addons/smart_core/'))}
    views = {
        identity.rsplit('.', 1)[-1]
        for records in (configuration or {}).get('changed_values', {}).values()
        for identity, changes in records.items() if changes
    }
    checks = set()
    if names & {'business_role.py', 'business_role_change.py', 'product_default_roles.py',
                'product_default_roles.xml', 'role_scope.py', 'business_role_security.xml',
                'business_role_capabilities.py', 'sc_business_role_capability_seed.xml'}:
        checks.update(('roles', 'enterprise', 'contract_duties', 'settlement_authority'))
    if names & {'enterprise_initialization.py', 'enterprise_initialization_views.xml',
                'enterprise_initialization_diagnosis.py', 'runtime_user_management.py',
                'runtime_user_management_views.xml', 'res_users.py', 'res_company.py',
                'runtime_user_defaults.xml', 'runtime_user_permission_groups.xml'}:
        checks.add('enterprise')
    if names & {'contract_settlement_capability_bridge.xml', 'sc_role_groups.xml',
                'sc_capability_groups.xml', 'sc_capability_group_seed.xml',
                'business_capability_group_metadata.xml', 'sc_record_rules.xml', 'ir.model.access.csv'}:
        checks.update(('contract_duties', 'settlement_authority', 'roles', 'payment_amount', 'approval'))
    if names & {'daily_contract_settlement.py', 'general_contract.py', 'contract_event.py'}:
        checks.add('contract_duties')
    if names & {'settlement_order.py', 'contract_business.py'}:
        # Only the known relationship candidate projection can skip these
        # companion checks. Writes, private lifecycle helpers and unclassified
        # class declarations can change which settlement duties actually work.
        for path in paths:
            name = PurePosixPath(path).name
            if name not in {'settlement_order.py', 'contract_business.py'}:
                continue
            candidate_methods = (
                {'_compute_contract_candidate_type', '_contract_domain_for_settlement'}
                if name == 'settlement_order.py' else set()
            )
            changed = _changed_methods(
                path, root=root, base=base, head=head,
                candidate_only_fields=('contract_candidate_type',) if candidate_methods else (),
            )
            if changed is None or not changed <= candidate_methods:
                checks.update(('contract_duties', 'settlement_authority'))
    if names & {'partner_business.py', 'supplier_type_data.xml', 'partner_views.xml'}:
        checks.add('supplier')
    if names & {'cost_code_data.xml', 'cost_domain.py', 'cost_domain_views.xml'}:
        checks.add('cost_code')
    if names & {'business_menu_facts.py', 'business_menu_fact_views.xml'}:
        checks.add('workbench')
    if names & {'office_admin_document.py', 'office_admin_document_views.xml'}:
        checks.add('documents')
    if names & {'hr_payroll_document.py', 'hr_payroll_document_views.xml', 'hr_payroll_form_productization_contract.xml'}:
        checks.add('payroll')
    if names & {'approval_policy.py', 'approval_policy_seed.xml', 'approval_policy_tier_sync.xml',
                'approval_policy_configuration.py', 'approval_reviewer_guard.py',
                'review_work_item_service.py', 'safety_management.py', 'tier_validation.py'} or (
        f'addons/{CONFIG_MODULE}/tests/test_approval_contract_closure.py' in paths
    ):
        checks.update(('approval', 'payment_reject'))
    if names & {'payment_request.py', 'payment_request_line.py', 'payment_request_views.xml'}:
        checks.add('payment_amount')
    if (names & {'payment_request_report.xml', 'ir_actions_report.py', 'document_layout.py'}
            or '_assert_payment_print_contract' in (changed_tests or ())):
        checks.update(('payment_amount', 'payment_print'))
    for path in paths:
        if path.endswith(('/models/core/payment_request.py', '/models/support/res_company.py',
                          '/handlers/file_download.py')):
            changed = _changed_methods(path, root=root, base=base, head=head)
            if changed is None or any(name.startswith((
                '_payment_print', '_amount_to_chinese_upper', '_compute_amount_uppercase',
                'get_views', 'action_sc_document_layout', '_report_', 'native_print_actions',
                '_handle_native_report', 'native_report_source_authority_contract',
            )) for name in changed):
                checks.update(('payment_amount', 'payment_print'))
    if names & {'payment_request.py', 'payment_request_tier_actions.xml', 'payment_request_tier_review_views.xml'}:
        checks.add('payment_reject')
    if 'view_project_cost_code_tree' in views:
        checks.add('cost_code')
    if 'view_sc_employee_work_phone_form' in views or 'runtime_user_management.py' in names:
        checks.add('employee')
    if views & {'view_business_role_assignment_wizard_form', 'view_sc_dashboard_cockpit_fact_form',
                'view_sc_office_admin_document_form'}:
        checks.add('unpublished_forms')
    if (names & {'fund_account_operation.py', 'quality_management.py', 'safety_management.py'}
            or any(view.startswith(('view_sc_plan_version_', 'view_sc_attendance_checkin_',
                                    'view_sc_financing_loan_', 'view_sc_self_funding_registration_',
                                    'view_sc_settlement_adjustment_', 'view_sc_treasury_reconciliation_',
                                    'view_sc_contract_event_', 'view_sc_workflow_instance_',
                                    'view_sc_quality_issue_', 'view_sc_safety_issue_', 'view_sc_fund_account_operation_',
                                    'view_sc_equipment_price_', 'view_sc_labor_price_', 'view_sc_subcontract_price_',
                                    'view_sc_hazard_source_', 'view_sc_safety_patrol_task_',
                                    'view_construction_contract_form', 'view_task_form_sc_state')) for view in views)):
        checks.add('native_operations')
    if f'addons/{CONFIG_MODULE}/tests/contract_duties.py' in paths:
        checks.add('contract_duties')
    if f'addons/{CONFIG_MODULE}/tests/contract_settlement_authority.py' in paths:
        checks.add('settlement_authority')
    if f'addons/{CONFIG_MODULE}/tests/test_user_feedback_business_views.py' in paths:
        checks.add('supplier')
    for method in changed_tests or ():
        if method.startswith(('_assert_enterprise_', '_assert_native_user_', '_assert_document_layout',
                              '_assert_saved_list_', '_install_scope_snapshot')):
            checks.add('enterprise')
        elif method.startswith(('_assert_payroll_', '_assert_project_salary_')):
            checks.add('payroll')
        elif method.startswith(('_assert_product_default_role', '_assert_configurable_role',
                                '_assert_office_admin_', '_assert_employee_role_')):
            checks.add('roles')
        elif method.startswith(('_assert_employee_work_phone', '_assert_personnel_profile')):
            checks.add('employee')
        elif method.startswith('_assert_cost_code_'):
            checks.add('cost_code')
        elif method.startswith('_assert_document_admin_'):
            checks.add('documents')
        elif method.startswith('_assert_native_fact_lifecycle'):
            checks.update(('workbench', 'documents', 'payroll'))
        elif method.startswith(('_assert_native_issue_', '_assert_native_catalog_', '_assert_native_draft_')):
            checks.add('native_operations')
        elif method == '_assert_unpublished_native_fact_forms':
            checks.add('unpublished_forms')
        elif method == '_assert_workbench_native_lifecycle':
            checks.add('workbench')
        elif method == '_assert_approval_uses_actual_tier_review':
            checks.add('approval')
        elif method == '_assert_payment_reject_action_inputs':
            checks.add('payment_reject')
        elif method == '_assert_payment_amount_permission_safety':
            checks.add('payment_amount')
    return sorted(checks)


def product_fact_closure_scope(paths, *, root=ROOT, base='', head='WORKTREE'):
    """Return the sole product-iteration proof when a product path changed.

    Odoo owns native authorization and execution behavior. The repository owns
    product fact installation and its generated-contract reconciliation only.
    This scope is deliberately closure-only so callers cannot append native
    authorization regressions to a product iteration plan.
    """
    policy = json.loads(
        (Path(__file__).resolve().parents[2] / POLICY).read_text(encoding='utf-8')
    )
    closure = policy.get('product_fact_closure')
    if not isinstance(closure, dict) or closure.get('schema') != 'product-fact-closure/v1':
        raise ValueError('invalid product fact closure policy')
    module = closure.get('module')
    target = closure.get('target')
    selector = closure.get('selector')
    test_path = closure.get('test_path')
    obligations = closure.get('evidence_obligations')
    patterns = closure.get('trigger_patterns')
    analysis_patterns = closure.get('native_analysis_trigger_patterns')
    forbidden = closure.get('forbidden_native_validation')
    if (
        module != CONFIG_MODULE
        or target != 'verify.product.fact_closure.orm'
        or not isinstance(selector, str)
        or not selector.startswith(f'*/{module}:')
        or test_path != f'addons/{module}/tests/test_scenario_direct_entry_initialization.py'
        or obligations != ['database_installation', 'installed_facts_to_generated_contract']
        or not isinstance(patterns, list)
        or not patterns
        or not all(isinstance(pattern, str) and pattern for pattern in patterns)
        or not isinstance(analysis_patterns, list)
        or not analysis_patterns
        or not all(isinstance(pattern, str) and pattern for pattern in analysis_patterns)
        or not isinstance(forbidden, list)
        or 'TestBusinessRole class execution' not in forbidden
    ):
        raise ValueError('invalid product fact closure policy')
    def installed_module_path(path):
        parts = PurePosixPath(path).parts
        return (
            len(parts) >= 3
            and parts[0] in ('addons', 'demo_addons', 'customer_addons')
            and (Path(root) / parts[0] / parts[1] / '__manifest__.py').is_file()
        )

    selected = sorted({
        path for path in paths
        if isinstance(path, str)
        and _matches(path, patterns)
        and installed_module_path(path)
    })
    if not selected:
        return None
    test_paths = {
        path for path in selected
        if '/tests/' in path or path.rsplit('/', 1)[-1].startswith('test_')
    }
    if (
        test_paths
        and test_paths == set(selected)
        and CONFIG_TEST_PATH not in test_paths
        and not _business_regressions(
            selected,
            None,
            root=root,
            base=base,
            head=head,
            changed_tests=(),
        )
    ):
        # Non-canonical validation helpers prove their own behavior through
        # focused static tests. They do not turn a test-only edit into a
        # product runtime or installation-fact change.
        return None
    mechanism_impact = assess(
        paths,
        root=root,
        base=base,
        head=head,
    )
    configuration_scope = (
        native_configuration_scope(
            selected,
            root=root,
            base=base,
            head=head,
        )
        if SHA.fullmatch(base or '')
        else None
    )
    native_field_scope = (
        native_model_field_scope(
            selected,
            root=root,
            base=base,
            head=head,
        )
        if SHA.fullmatch(base or '')
        else None
    )
    configuration_paths = set()
    if (
        configuration_scope
        and not configuration_scope.get('unresolved_fact_scope')
    ):
        configuration_paths.update(configuration_scope.get('paths') or ())
    field_paths = set()
    if (
        native_field_scope
        and native_field_scope.get('mapping_status') == 'ready'
    ):
        field_paths.update(native_field_scope.get('source_paths') or ())
        field_paths.difference_update(
            native_field_scope.get('non_field_changed_paths') or ()
        )
    residual_runtime_paths = sorted(
        set(selected)
        - configuration_paths
        - field_paths
        - test_paths
    )
    changed_tests, uncertain_tests = set(), False
    if CONFIG_TEST_PATH in selected:
        changed_tests, uncertain_tests = _method_delta(CONFIG_TEST_PATH, root=root, base=base, head=head)
    native_analysis_required = any(
        _matches(path, analysis_patterns) and (
            path != CONFIG_TEST_PATH or uncertain_tests
            or changed_tests & {'_assert_boolean_analysis', '_assert_installed_report_aggregation'}
        ) for path in selected
    )
    configuration_scope = native_widget_impact(configuration_scope, selected, root=root, base=base, head=head)
    if configuration_scope is not None:
        configuration_scope = {
            **configuration_scope,
            'mechanism_changed': mechanism_impact['mechanism_changed'],
            'contract_generation_changed': (
                mechanism_impact['contract_generation_changed']
            ),
            'runtime_dispatch_changed': (
                mechanism_impact['runtime_dispatch_changed']
            ),
            'mechanism_evidence_status': (
                mechanism_impact['mechanism_evidence_status']
            ),
            'alignment': mechanism_impact['alignment'],
        }
    regressions = _business_regressions(selected, configuration_scope, root=root, base=base, head=head, changed_tests=changed_tests)
    if regressions or native_analysis_required:
        # Bind obligations to the same scope digest on local and remote runs.
        configuration_scope = dict(configuration_scope or {
            'regression_only': True, 'paths': [], 'module': module,
            'target': target, 'test_path': test_path, 'selector': selector,
            'selectors': [selector], 'reason': PRODUCT_FACT_CLOSURE_REASON,
            'base': base, 'head': head,
        })
        if regressions:
            configuration_scope['business_regressions'] = regressions
        if native_analysis_required:
            configuration_scope['native_analysis_required'] = True
    scope_payload = {
        'configuration_fact_scope': configuration_scope,
        'native_field_scope': native_field_scope,
    }
    scope_sha256 = hashlib.sha256(
        json.dumps(
            scope_payload,
            ensure_ascii=True,
            sort_keys=True,
            separators=(',', ':'),
        ).encode('utf-8')
    ).hexdigest()
    return {
        'schema': closure['schema'],
        'module': module,
        'target': target,
        'selector': selector,
        'selectors': [selector],
        'test_path': test_path,
        'paths': selected,
        'configuration_fact_scope': configuration_scope,
        'native_field_scope': native_field_scope,
        'scope_sha256': scope_sha256,
        'residual_runtime_paths': residual_runtime_paths,
        'test_paths': sorted(test_paths),
        'product_fact_only': not residual_runtime_paths,
        'native_analysis_required': native_analysis_required,
        'base': base,
        'head': head,
        'evidence_obligations': obligations,
        'forbidden_native_validation': forbidden,
        'reason': PRODUCT_FACT_CLOSURE_REASON,
    }


def product_fact_closure_policy(root=ROOT):
    """Return the validated sole product ORM target contract."""
    policy = json.loads((Path(root) / POLICY).read_text(encoding='utf-8'))
    closure = policy.get('product_fact_closure')
    if (
        not isinstance(closure, dict)
        or closure.get('schema') != 'product-fact-closure/v1'
        or closure.get('target') != 'verify.product.fact_closure.orm'
        or not isinstance(closure.get('selector'), str)
        or not closure['selector'].strip()
    ):
        raise ValueError('invalid product fact closure contract')
    return closure


def assert_product_fact_closure_selectors(scope, selectors):
    """Fail closed when a product iteration selects anything except its proof."""
    if not isinstance(scope, dict) or scope.get('schema') != 'product-fact-closure/v1':
        raise ValueError('product fact closure scope is required')
    expected = scope.get('selector')
    if not isinstance(expected, str) or not expected:
        raise ValueError('product fact closure selector is required')
    actual = sorted(set(selectors or []))
    if actual != [expected]:
        raise ValueError(
            'Odoo native or unrelated validation is forbidden in product iteration: '
            + ', '.join(actual or ['<none>'])
        )


def _without_field_declarations(tree):
    for node in ast.walk(tree):
        if not isinstance(node, ast.ClassDef):
            continue
        kept = []
        for statement in node.body:
            if isinstance(statement, ast.Assign) and len(statement.targets) == 1:
                target = statement.targets[0]
                value = statement.value
                if (
                    isinstance(target, ast.Name)
                    and isinstance(value, ast.Call)
                    and isinstance(value.func, ast.Attribute)
                    and isinstance(value.func.value, ast.Name)
                    and value.func.value.id == "fields"
                ):
                    continue
            kept.append(statement)
        node.body = kept
    return ast.dump(tree, include_attributes=False)


def _is_field_assignment(statement):
    return (
        isinstance(statement, ast.Assign)
        and len(statement.targets) == 1
        and isinstance(statement.targets[0], ast.Name)
        and isinstance(statement.value, ast.Call)
        and isinstance(statement.value.func, ast.Attribute)
        and isinstance(statement.value.func.value, ast.Name)
        and statement.value.func.value.id == "fields"
    )


def _is_docstring(statement):
    return (
        isinstance(statement, ast.Expr)
        and isinstance(statement.value, ast.Constant)
        and isinstance(statement.value.value, str)
    )


def _is_model_identity(statement):
    return (
        isinstance(statement, ast.Assign)
        and len(statement.targets) == 1
        and isinstance(statement.targets[0], ast.Name)
        and statement.targets[0].id in {"_name", "_inherit"}
        and isinstance(statement.value, ast.Constant)
        and isinstance(statement.value.value, str)
    )


def _new_model_has_non_field_logic(text, path):
    """Tell whether a newly added model file owns behavior beyond fields."""
    tree = ast.parse(text, filename=path)
    for statement in tree.body:
        if isinstance(statement, (ast.Import, ast.ImportFrom)):
            continue
        if _is_docstring(statement):
            continue
        if not isinstance(statement, ast.ClassDef):
            return True
        if statement.decorator_list or statement.keywords:
            return True
        for base in statement.bases:
            if not (
                isinstance(base, ast.Attribute)
                and isinstance(base.value, ast.Name)
                and base.value.id == "models"
                and base.attr in {"Model", "TransientModel", "AbstractModel"}
            ):
                return True
        for member in statement.body:
            if (
                _is_docstring(member)
                or _is_model_identity(member)
                or _is_field_assignment(member)
            ):
                continue
            return True
    return False


def native_model_field_declaration_only(paths, *, root=ROOT, base='', head='WORKTREE'):
    """Return model files whose complete AST delta is field declarations.

    Non-model files are separate responsibilities and must not hide a precise
    field declaration delta in a mixed development change.
    """
    if not SHA.fullmatch(base or ''):
        return None
    product = sorted({
        path for path in paths
        if re.fullmatch(
            r'(?:addons|demo_addons|customer_addons)/[a-z0-9_]+/models?/.+\.py',
            path,
        )
    })
    if not product:
        return None

    def source(path, revision):
        if revision == 'WORKTREE':
            file = root / path
            if file.is_symlink():
                raise ValueError('symlink model declaration')
            return file.read_text()
        return _git(root, 'show', f'{revision}:{path}')

    selected = []
    try:
        for path in product:
            old = ast.parse(source(path, base), filename=path)
            new = ast.parse(source(path, head), filename=path)
            if _without_field_declarations(old) == _without_field_declarations(new):
                selected.append(path)
    except (OSError, SyntaxError, subprocess.SubprocessError):
        return None
    return selected or None


def _literal_ast_value(node):
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, (ast.List, ast.Tuple)):
        values = [_literal_ast_value(item) for item in node.elts]
        if any(value is _UNRESOLVED for value in values):
            return _UNRESOLVED
        return values if isinstance(node, ast.List) else tuple(values)
    if isinstance(node, ast.Dict):
        keys = [_literal_ast_value(item) for item in node.keys]
        values = [_literal_ast_value(item) for item in node.values]
        if any(value is _UNRESOLVED for value in keys + values):
            return _UNRESOLVED
        return dict(zip(keys, values))
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        value = _literal_ast_value(node.operand)
        return -value if isinstance(value, (int, float)) else _UNRESOLVED
    return _UNRESOLVED


_UNRESOLVED = object()


def _model_identity(class_node):
    values = {}
    for statement in class_node.body:
        if (
            isinstance(statement, ast.Assign)
            and len(statement.targets) == 1
            and isinstance(statement.targets[0], ast.Name)
            and statement.targets[0].id in {"_name", "_inherit"}
        ):
            values[statement.targets[0].id] = statement.value
    if "_name" in values:
        value = _literal_ast_value(values["_name"])
    else:
        value = _literal_ast_value(values.get("_inherit"))
        if isinstance(value, (list, tuple)):
            value = value[0] if len(value) == 1 else _UNRESOLVED
    return value if isinstance(value, str) and value else None


def _declared_fields(text, path):
    result = {}
    tree = ast.parse(text, filename=path)
    for node in ast.walk(tree):
        if not isinstance(node, ast.ClassDef):
            continue
        model = _model_identity(node)
        attrs = {
            stmt.targets[0].id: _literal_ast_value(stmt.value)
            for stmt in node.body if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1
            and isinstance(stmt.targets[0], ast.Name)
            and stmt.targets[0].id in {"_name", "_inherit", "_inherits"}
        }
        parents = attrs.get("_inherit", [])
        if isinstance(parents, str):
            parents = [parents]
        owns_model = (
            attrs.get("_name") == model and "_inherits" not in attrs
            and isinstance(parents, (list, tuple)) and model not in parents
        )
        extends_model = (
            model is not None and "_name" not in attrs and "_inherits" not in attrs
            and isinstance(parents, (list, tuple)) and tuple(parents) == (model,)
        )
        for statement in node.body:
            if not (
                isinstance(statement, ast.Assign)
                and len(statement.targets) == 1
                and isinstance(statement.targets[0], ast.Name)
                and isinstance(statement.value, ast.Call)
                and isinstance(statement.value.func, ast.Attribute)
                and isinstance(statement.value.func.value, ast.Name)
                and statement.value.func.value.id == "fields"
            ):
                continue
            result[(node.name, statement.targets[0].id)] = {
                "call": statement.value,
                "model": model,
                "class": node.name,
                "owns_model": owns_model,
                "extends_model": extends_model,
            }
    return result


def module_manifest_path(module, *, root=ROOT):
    for folder in ("addons", "demo_addons", "customer_addons"):
        path = root / folder / module / "__manifest__.py"
        if path.is_file():
            return path
    return None


def module_dependency_closure(module, *, root=ROOT):
    """Return the static repository dependency closure for one installed module."""
    closure = set()
    pending = [module]
    while pending:
        current = pending.pop()
        if current in closure:
            continue
        manifest = module_manifest_path(current, root=root)
        if manifest is None:
            if current == module:
                return None
            # Dependencies supplied by Odoo itself are outside this repository.
            # They remain platform prerequisites; only repository-owned module
            # manifests are traversed.
            continue
        closure.add(current)
        try:
            payload = ast.literal_eval(manifest.read_text(encoding="utf-8"))
        except (OSError, SyntaxError, ValueError):
            return None
        depends = payload.get("depends") if isinstance(payload, dict) else None
        if (
            not isinstance(depends, list)
            or any(not isinstance(item, str) or not item for item in depends)
        ):
            return None
        pending.extend(depends)
    return closure


def _expected_case_suffixes(selectors):
    result = []
    for selector in selectors:
        normalized = str(selector).removeprefix('*/')
        if ':' not in normalized:
            raise ValueError('invalid local.test selector')
        result.append(':' + normalized.split(':', 1)[1])
    return result


_SCOPE_UNSET = object()


def _run_local_test_with_evidence(
    command,
    env,
    *,
    evidence_dir=None,
    expected_head='',
    expected_selectors=(),
    expected_configuration_scope=_SCOPE_UNSET,
    expected_native_field_scope=_SCOPE_UNSET,
):
    result = subprocess.run(
        command,
        cwd=ROOT,
        env=env,
        text=True,
        capture_output=True,
    )
    print(result.stdout, end='')
    print(result.stderr, end='')
    if result.returncode:
        return result.returncode
    match = LOCAL_TEST_RECEIPT.search(result.stdout)
    if not match:
        raise ValueError('local.test receipt path is missing')
    receipt_path = Path(match.group(1).strip())
    if not receipt_path.is_absolute():
        receipt_path = ROOT / receipt_path
    receipt_bytes = receipt_path.read_bytes()
    receipt = json.loads(receipt_bytes)
    if (
        receipt.get('schema') != 'local-test-execution/v1'
        or receipt.get('status') != 'passed'
        or receipt.get('source_unchanged') is not True
        or receipt.get('test_surface_unchanged') is not True
        or receipt.get('profile_unchanged') is not True
        or receipt.get('image_unchanged') is not True
        or receipt.get('cleanup') not in {'removed_exact_carrier', 'absent'}
        or type(receipt.get('count')) is not int
        or receipt['count'] <= 0
    ):
        raise ValueError('local.test receipt is not a clean non-zero pass')
    if expected_head and receipt.get('head') != expected_head:
        raise ValueError('local.test receipt head drifted')
    if os.environ.get('GITHUB_ACTIONS') == 'true' and receipt.get('dirty'):
        raise ValueError('CI local.test receipt must be from a clean candidate')
    log_path = Path(str(receipt.get('log') or ''))
    if not log_path.is_absolute():
        log_path = ROOT / log_path
    log_bytes = log_path.read_bytes()
    if receipt.get('log_sha256') != hashlib.sha256(log_bytes).hexdigest():
        raise ValueError('local.test receipt log hash mismatch')
    cases = receipt.get('cases')
    if not isinstance(cases, list) or len(cases) != receipt['count']:
        raise ValueError('local.test receipt case count mismatch')
    for suffix in _expected_case_suffixes(expected_selectors):
        if not any(suffix in case for case in cases):
            raise ValueError('local.test receipt is missing the expected selector')
    if (
        expected_configuration_scope is not _SCOPE_UNSET
        or expected_native_field_scope is not _SCOPE_UNSET
    ):
        try:
            from scripts.ci.product_fact_closure_evidence import scope_identity
        except ImportError:
            from product_fact_closure_evidence import scope_identity
        configuration_scope, native_field_scope, scope_sha256 = scope_identity(
            None
            if expected_configuration_scope is _SCOPE_UNSET
            else expected_configuration_scope,
            None
            if expected_native_field_scope is _SCOPE_UNSET
            else expected_native_field_scope,
        )
        if (
            receipt.get('configuration_fact_scope') != configuration_scope
            or receipt.get('native_field_scope') != native_field_scope
            or receipt.get('scope_sha256') != scope_sha256
        ):
            raise ValueError('local.test receipt scope differs from plan')
    if evidence_dir is not None:
        evidence_dir = Path(evidence_dir)
        evidence_dir.mkdir(parents=True, exist_ok=True)
        (evidence_dir / 'local-test-receipt.json').write_bytes(receipt_bytes)
        shutil.copyfile(log_path, evidence_dir / 'execution.log')
    return 0


def _declared_default(old_call, new_call, field_type, keywords):
    """Only direct declaration facts with a corresponding installed assertion."""
    if any(k.arg is None for k in new_call.keywords) or {"related", "compute", "company_dependent"} & keywords.keys():
        return _UNRESOLVED
    retiring = "default" not in keywords
    if retiring:
        # The field remains present. The ORM must prove that no default survived.
        if old_call is None or old_call.func.attr != field_type:
            return _UNRESOLVED
        if field_type == "Many2one":
            return None
        if field_type != "Selection" or "selection_add" in keywords:
            return _UNRESOLVED
        previous = {kw.arg: kw.value for kw in old_call.keywords}
        if "default" not in previous or {None, "related", "compute", "company_dependent", "selection_add"} & previous.keys():
            return _UNRESOLVED
        before = old_call.args[0] if old_call.args else previous.get("selection")
        after = new_call.args[0] if new_call.args else keywords.get("selection")
        if not before or not after or ast.dump(before) != ast.dump(after):
            return _UNRESOLVED
        # The old provider must pass the same literal membership checks as a new default.
        keywords = previous
        new_call = old_call
    if field_type != "Selection" or "selection_add" in keywords:
        return _UNRESOLVED
    value = _literal_ast_value(keywords["default"])
    choices = _literal_ast_value(new_call.args[0] if new_call.args else keywords.get("selection"))
    if not isinstance(value, str) or not value or not isinstance(choices, (list, tuple)):
        return _UNRESOLVED
    if not all(isinstance(pair, (list, tuple)) and len(pair) == 2
               and all(isinstance(item, str) and item for item in pair) for pair in choices):
        return _UNRESOLVED
    keys = [pair[0] for pair in choices]
    if value not in keys or len(set(keys)) != len(keys):
        return _UNRESOLVED
    return None if retiring else value


def _field_change_properties(old_call, new_call, *, field_name, owns_model=False, adds_extension_field=False):
    call = new_call or old_call
    field_type = call.func.attr
    reasons = []
    if field_type not in FIELD_CONTRACT_TYPES:
        reasons.append(f"unsupported field type: {field_type}")
    if new_call is None:
        reasons.append("field removal requires an explicit result-mapping obligation")
        return field_type, {}, reasons
    positionals = FIELD_POSITIONAL_ARGS.get(field_type)
    if new_call.args and positionals is None:
        reasons.append(
            f"unsupported positional arguments for field type: {field_type}"
        )
    old_keywords = {
        item.arg: item.value
        for item in (old_call.keywords if old_call is not None else [])
        if item.arg
    }
    new_keywords = {item.arg: item.value for item in new_call.keywords if item.arg}
    new_keyword_properties = {
        "relation" if name == "comodel_name" else name
        for name in new_keywords
    }
    properties = {}
    property_sources = {}

    def assign_property(name, value, source):
        mapped = "relation" if name == "comodel_name" else name
        if mapped == "string" and value is None:
            value = field_name
        if mapped in properties and properties[mapped] != value:
            reasons.append(f"conflicting field declaration values: {mapped}")
            return
        properties[mapped] = value
        property_sources[mapped] = source

    if positionals is not None:
        for index in range(max(
            len(old_call.args) if old_call is not None else 0,
            len(new_call.args),
        )):
            before = (
                ast.dump(old_call.args[index])
                if old_call is not None and index < len(old_call.args)
                else ""
            )
            after = (
                ast.dump(new_call.args[index])
                if index < len(new_call.args)
                else ""
            )
            if before == after:
                continue
            name = positionals.get(index)
            if name is None:
                reasons.append(f"unsupported positional field argument index: {index}")
                continue
            mapped = "relation" if name == "comodel_name" else name
            if index >= len(new_call.args) and mapped in new_keyword_properties:
                # The same semantic value moved from a positional argument to
                # an equivalent keyword. The keyword delta below owns it.
                continue
            value = (
                _literal_ast_value(new_call.args[index])
                if index < len(new_call.args)
                else None
            )
            if value is _UNRESOLVED:
                reasons.append(
                    f"dynamic positional field argument requires explicit mapping: {index}"
                )
                continue
            if name == "comodel_name" and not isinstance(value, str):
                reasons.append("dynamic relation target requires explicit mapping")
                continue
            assign_property(name, value, f"positional:{index}")
    for name in sorted(set(old_keywords) | set(new_keywords)):
        before = ast.dump(old_keywords[name]) if name in old_keywords else ""
        after = ast.dump(new_keywords[name]) if name in new_keywords else ""
        if before == after:
            continue
        if name == "default" and (owns_model or (adds_extension_field and old_call is None)):
            expected = _declared_default(old_call, new_call, field_type, new_keywords)
            if expected is not _UNRESOLVED:
                assign_property(name, expected, "keyword:default")
                continue
        if name == "group_operator" and field_type == "Monetary" and name in new_keywords:
            value = _literal_ast_value(new_keywords[name])
            if value is False:
                assign_property(name, False, "keyword:group_operator")
                continue
        if name == "check_company":
            value = _literal_ast_value(new_keywords[name]) if name in new_keywords else _UNRESOLVED
            if field_type == "Many2one" and type(value) is bool:
                assign_property(name, value, "keyword:check_company")
            else:
                reasons.append("check_company requires a boolean literal on Many2one")
            continue
        if name == "compute_sudo":
            value = _literal_ast_value(new_keywords[name]) if name in new_keywords else _UNRESOLVED
            compute = _literal_ast_value(new_keywords.get("compute"))
            if (
                type(value) is bool and isinstance(compute, str) and compute
                and "related" not in new_keywords and all(item.arg for item in new_call.keywords)
            ):
                assign_property(name, value, "keyword:compute_sudo")
            else:
                reasons.append("compute_sudo requires a boolean literal on an explicit computed field")
            continue
        # Odoo derives the copy default from the field declaration.
        if name in FIELD_UNRESOLVED_KWARGS or (name == "copy" and name not in new_keywords):
            reasons.append(f"field semantic mapping required: {name}")
            continue
        if name not in FIELD_STATIC_KWARGS:
            reasons.append(f"unsupported field declaration keyword: {name}")
            continue
        mapped = "relation" if name == "comodel_name" else name
        if (
            name not in new_keywords
            and property_sources.get(mapped, "").startswith("positional:")
        ):
            # The same semantic value moved from a keyword to a positional.
            continue
        value = (
            _literal_ast_value(new_keywords[name])
            if name in new_keywords
            else FIELD_KEYWORD_DEFAULTS.get(name)
        )
        if value is _UNRESOLVED:
            reasons.append(f"dynamic field declaration requires explicit mapping: {name}")
            continue
        if name == "tracking" and (type(value) not in (bool, int) or value < 0):
            reasons.append("tracking requires a boolean or non-negative integer")
            continue
        assign_property(name, value, f"keyword:{name}")
    return field_type, properties, reasons


def _valid_native_fallback(removal):
    if set(removal) != {"native_fallback"}:
        return False
    fallback = removal["native_fallback"]
    if not isinstance(fallback, dict) or set(fallback) != {"properties", "labels"}:
        return False
    properties = fallback["properties"]
    supported_properties = FIELD_STATIC_KWARGS - {"comodel_name"}
    supported_properties |= {"change_default", "unaccent"}
    if (
        not isinstance(properties, dict)
        or not properties.keys() <= supported_properties
        or not isinstance(properties.get("string"), str)
        or not properties["string"].strip()
    ):
        return False
    labels = fallback["labels"]
    return isinstance(labels, dict) and all(
        re.fullmatch(r"[a-z]{2,3}_[A-Z]{2}", lang)
        and isinstance(label, str)
        and label.strip()
        for lang, label in labels.items()
    )


def native_model_field_scope(paths, *, root=ROOT, base="", head="WORKTREE"):
    """Resolve changed field declarations to exact installed-fact assertions."""
    if not SHA.fullmatch(base or ''):
        return None
    candidates = sorted({
        path for path in paths
        if re.fullmatch(
            r'(?:addons|demo_addons|customer_addons)/[a-z0-9_]+/models?/.+\.py',
            path,
        )
    })
    if not candidates:
        return None

    def source(path, revision):
        if revision == "WORKTREE":
            file = root / path
            if file.is_symlink():
                raise ValueError("symlink model declaration")
            return file.read_text()
        return _git(root, "show", f"{revision}:{path}")

    def exists(path, revision):
        if revision == "WORKTREE":
            file = root / path
            if file.is_symlink():
                raise ValueError("symlink model declaration")
            return file.is_file()
        result = subprocess.run(
            ["git", "ls-tree", revision, "--", path],
            cwd=root,
            check=True,
            capture_output=True,
            text=True,
        )
        return bool(result.stdout.strip())

    def baseline_declares(model, field_name):
        result = subprocess.run(
            ["git", "grep", "-l", "-z", "-F", field_name, base, "--", "addons", "demo_addons", "customer_addons"],
            cwd=root, capture_output=True, text=True,
        )
        if result.returncode != 1:
            result.check_returncode()
        for entry in filter(None, result.stdout.split("\0")):
            path = entry.partition(":")[2]
            if re.fullmatch(r"(?:addons|demo_addons|customer_addons)/[a-z0-9_]+/models?/.+\.py", path):
                if any(
                    identity[1] == field_name and row["model"] == model
                    for identity, row in _declared_fields(source(path, base), path).items()
                ):
                    return True
        return False

    removals = None
    modules = {}
    blocked = []
    source_paths = []
    non_field_changed_paths = []
    added_paths = []
    deleted_paths = []
    modified_paths = []
    for path in candidates:
        try:
            old_exists = exists(path, base)
            new_exists = exists(path, head)
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            blocked.append(
                f"{path}: model source presence could not be read: "
                f"{type(exc).__name__}: {exc}"
            )
            continue
        if not old_exists and not new_exists:
            blocked.append(
                f"{path}: model source is absent in both base and candidate"
            )
            continue
        if old_exists and new_exists:
            modified_paths.append(path)
        elif new_exists:
            added_paths.append(path)
        else:
            deleted_paths.append(path)
        try:
            old_text = source(path, base) if old_exists else None
            new_text = source(path, head) if new_exists else None
            old = _declared_fields(old_text, path) if old_text else {}
            new = _declared_fields(new_text, path) if new_text else {}
            if old_text is not None and new_text is not None and (
                _without_field_declarations(
                    ast.parse(old_text, filename=path)
                )
                != _without_field_declarations(
                    ast.parse(new_text, filename=path)
                )
            ):
                non_field_changed_paths.append(path)
            elif old_text is None and new_text is not None and (
                _new_model_has_non_field_logic(new_text, path)
            ):
                non_field_changed_paths.append(path)
            elif new_text is None and old_text is not None and (
                _new_model_has_non_field_logic(old_text, path)
            ):
                non_field_changed_paths.append(path)
        except (OSError, SyntaxError, subprocess.SubprocessError) as exc:
            blocked.append(
                f"{path}: model field declarations could not be read: "
                f"{type(exc).__name__}: {exc}"
            )
            continue
        module = path.split("/", 2)[1]
        path_changed_fields = 0
        prior_model_fields = {(row["model"], identity[1]) for identity, row in old.items()}
        for identity in sorted(set(old) | set(new)):
            old_row = old.get(identity)
            new_row = new.get(identity)
            change = (
                "added"
                if old_row is None
                else "removed"
                if new_row is None
                else "modified"
            )
            before = ast.dump(old_row["call"]) if old_row else ""
            after = ast.dump(new_row["call"]) if new_row else ""
            if before == after:
                continue
            row = new_row or old_row
            model = row.get("model")
            if not model:
                blocked.append(f"{path}:{identity[1]}: model identity is not static")
                continue
            adds_extension_field = (
                change == "added" and new_row["extends_model"]
                and identity[1].startswith("sc_") and (model, identity[1]) not in prior_model_fields
                and any(item.arg == "default" for item in new_row["call"].keywords)
                and not baseline_declares(model, identity[1])
            )
            field_type, properties, reasons = _field_change_properties(
                old_row["call"] if old_row else None,
                new_row["call"] if new_row else None,
                field_name=identity[1],
                owns_model=bool(new_row and new_row["owns_model"] and (
                    not old_row or (old_row["owns_model"] and old_row["model"] == model)
                )),
                adds_extension_field=adds_extension_field,
            )
            result_mapping = (
                {"added_field_provider": module}
                if adds_extension_field and "default" in properties else {}
            )
            if change == "removed":
                if removals is None:
                    removals = (
                        json.loads(source(POLICY, head)).get("native_field_removals", {})
                        if exists(POLICY, head) else {}
                    )
                removal = removals.get(path, {}).get(model, {}).get(identity[1])
                if isinstance(removal, dict):
                    keys = set(removal)
                    if keys in ({"replacement"}, {"replacement", "replacement_type"}):
                        replacement = removal["replacement"]
                        valid = replacement is None and keys == {"replacement"} or (
                            isinstance(replacement, str)
                            and replacement != identity[1]
                            and re.fullmatch(r"[a-z][a-z0-9_]*", replacement)
                            and ("replacement_type" not in removal or (
                                field_type == "Char" and removal["replacement_type"] == "monetary"
                            ))
                        )
                    else:
                        valid = _valid_native_fallback(removal)
                    if valid:
                        reasons.remove("field removal requires an explicit result-mapping obligation")
                        result_mapping = {"removed_field_result": removal}
            if reasons:
                blocked.extend(
                    f"{path}:{identity[1]}: {reason}" for reason in reasons
                )
            path_changed_fields += 1
            modules.setdefault(module, []).append({
                "path": path,
                "model": model,
                "field": identity[1],
                "class": row["class"],
                "field_type": FIELD_CONTRACT_TYPES.get(field_type, field_type),
                "change": change,
                "properties": properties,
                **result_mapping,
            })
        if path_changed_fields:
            source_paths.append(path)
    if not source_paths and not blocked:
        return None
    for module in modules:
        closure = module_dependency_closure(module, root=root)
        if closure is None:
            blocked.append(f"{module}: dependency closure is not statically resolvable")
        elif "smart_core" not in closure:
            blocked.append(
                f"{module}: installed dependency closure does not include smart_core"
            )
    module_rows = [
        {
            "module": module,
            "fields": sorted(fields, key=lambda row: (row["model"], row["field"])),
        }
        for module, fields in sorted(modules.items())
    ]
    return {
        "schema_version": "native-model-field-scope/v1",
        "mapping_status": "blocked" if blocked else "ready",
        "blocked_reasons": sorted(set(blocked)),
        "base": base,
        "head": head,
        "source_paths": source_paths,
        "non_field_changed_paths": sorted(set(non_field_changed_paths)),
        "added_paths": sorted(set(added_paths)),
        "deleted_paths": sorted(set(deleted_paths)),
        "modified_paths": sorted(set(modified_paths)),
        "modules": module_rows,
    }



def reviewed_generation_baseline(*, root=ROOT, base='', head=''):
    """Select approved assertions for exact reviewed product inputs, not a branch.

    This is execution selection, never evidence reuse or a passing receipt.
    New product inputs invalidate the mapping; ordinary configuration diffs use
    native_configuration_scope instead. P4 tools retain their independent checks.
    """
    if not SHA.fullmatch(base) or not (SHA.fullmatch(head) or head == 'WORKTREE'):
        return None
    def git(*args):
        return subprocess.run(['git', *args], cwd=root, check=True,
                              capture_output=True, text=True, timeout=20).stdout.strip()
    try:
        revision = git('rev-parse', 'HEAD') if head == 'WORKTREE' else head
        inventory = json.loads((root / 'config/ci/contract_generation_mechanisms_v1.json').read_text())
        for row in inventory.get('reviewed_baselines', []):
            anchor = row['reviewed_input_head']
            if row['base'] != base or not SHA.fullmatch(anchor):
                continue
            if git('merge-base', base, revision) != base or git('merge-base', anchor, revision) != anchor:
                continue
            # Bind every backend product input, including additions/deletions,
            # plus shared protocol and runtime dependencies. Test carriers are
            # assertions, selected below; they are not product fact authority.
            inputs = ('addons', 'demo_addons', 'customer_addons', 'contracts',
                      'docs/architecture/unified_page_contract_v2', 'requirements.txt',
                      'requirements-dev.txt', 'Dockerfile', 'docker', 'config/tenant',
                      'docker-compose*.yml', 'compose*.yml', 'scripts/test',
                      'scripts/dev/local_test_runner.py')
            revisions = (anchor,) if head == 'WORKTREE' else (anchor, head)
            paths = git('diff', '--name-only', '--no-renames', *revisions, '--', *inputs).splitlines()
            if head == 'WORKTREE':
                paths += git('ls-files', '--others', '--exclude-standard', '--', *inputs).splitlines()
            if any('/tests/' not in path for path in paths):
                continue
            module = 'smart_construction_core'
            tests = {
                f'addons/{module}/tests/test_product_capability_contract_matrix.py': [
                    'TestProductCapabilityContractMatrix.test_all_product_handling_capabilities_align_with_contract_facts',
                    'TestProductCapabilityContractMatrix.test_all_product_action_controls_align_with_native_contract_facts'],
                f'addons/{module}/tests/test_scenario_direct_entry_initialization.py': [
                    'TestScenarioDirectInitialization.test_installed_database_facts_match_contract'],
            }
            return {**row, 'module': module, 'tests': tests,
                    'selectors': [f'/{module}:{test}' for values in tests.values() for test in values]}
    except (OSError, KeyError, ValueError, subprocess.SubprocessError):
        return None
    return None

def native_configuration_xml(path, text):
    """Normalize Odoo ACL CSV declarations into the existing fact vocabulary."""
    if not path.endswith('.csv'):
        return text
    if Path(path).name != 'ir.model.access.csv':
        raise ValueError('CSV model requires explicit installed-result mapping: ' + path)
    reader = csv.DictReader(io.StringIO(text))
    required = {'id', 'name', 'model_id:id', 'group_id:id',
                'perm_read', 'perm_write', 'perm_create', 'perm_unlink'}
    if not reader.fieldnames or set(reader.fieldnames) != required or len(reader.fieldnames) != len(required):
        raise ValueError('unsupported ACL CSV columns')
    tree = ElementTree.Element('odoo')
    for row in reader:
        if None in row or any(value is None for value in row.values()) or not row['id']:
            raise ValueError('malformed ACL CSV row')
        record = ElementTree.SubElement(tree, 'record', id=row['id'], model='ir.model.access')
        for column, value in row.items():
            if column == 'id':
                continue
            field = ElementTree.SubElement(record, 'field', name=column.split(':')[0])
            if column.endswith(':id'):
                field.set('ref', value) if value else field.set('eval', 'False')
            elif column.startswith('perm_'):
                if value not in ('0', '1'):
                    raise ValueError('invalid ACL boolean: ' + column)
                field.set('eval', 'True' if value == '1' else 'False')
            else:
                field.text = value
    return ElementTree.tostring(tree, encoding='unicode')


def _menu_reload_names(domain):
    if (
        not isinstance(domain, list) or len(domain) != 4
        or domain[0] != ('module', '=', CONFIG_MODULE)
        or domain[2:] != [('model', '=', 'ir.ui.menu'), ('noupdate', '=', True)]
        or domain[-1][2] is not True
        or not isinstance(domain[1], tuple) or len(domain[1]) != 3
        or domain[1][0] != 'name'
    ):
        raise ValueError('unsupported native menu XMLID reload')
    _, operator, value = domain[1]
    names = [value] if operator == '=' else value if operator == 'in' else None
    if (
        not isinstance(names, list) or not names
        or not all(isinstance(name, str) and re.fullmatch(r'menu_sc_[a-z0-9_]+', name) for name in names)
        or len(set(names)) != len(names)
    ):
        raise ValueError('unsupported native menu XMLID reload')
    return names


def initialization_function_declarations(path, text):
    """Validate and describe the registered installation fact functions."""
    tree = ElementTree.fromstring(text)
    if tree.tag != 'odoo':
        raise ValueError('not a native configuration document')
    containers = tree.findall('data')
    if (
        len(containers) != 1
        or any(child.tag != 'data' for child in list(tree))
    ):
        raise ValueError(
            'installation fact document requires one data block'
        )
    declarations = []
    for node in list(containers[0]):
        if node.tag != 'function':
            raise ValueError(
                'installation declaration outside registered fact loaders'
            )
        model = node.get('model')
        name = node.get('name')
        allowed = INITIALIZATION_FUNCTIONS.get(model, {})
        required_attributes = {'model', 'name'}
        if (
            name not in allowed
            or not required_attributes.issubset(node.attrib)
            or set(node.attrib) - required_attributes
            not in (set(), {'context'})
        ):
            raise ValueError(
                'unregistered installation fact function: '
                f'{model}.{name}'
            )
        if (
            model == 'ir.ui.menu'
            and name == 'write'
            and ast.literal_eval(node.get('context', '{}'))
            != {'lang': 'en_US'}
        ):
            raise ValueError(
                'installation menu correction context is not registered'
            )
        if (
            (model, name) != ('ir.ui.menu', 'write')
            and node.get('context') is not None
        ):
            raise ValueError(
                'installation function context is not registered'
            )
        values = list(node)
        spec = allowed[name]
        expected_count = len(spec) if isinstance(spec, tuple) else spec
        if (
            len(values) != expected_count
        ):
            raise ValueError(
                'installation function requires literal fact arguments'
            )
        argument_kinds = spec if isinstance(spec, tuple) else ('literal',) * expected_count
        arguments = []
        for argument, expected_kind in zip(values, argument_kinds):
            if expected_kind == 'search':
                operands = list(argument)
                if (
                    argument.tag != 'function'
                    or argument.get('model') != model
                    or argument.get('name') != 'search'
                    or set(argument.attrib) != {'model', 'name'}
                    or not 1 <= len(operands) <= 2
                ):
                    raise ValueError(
                        'installation function requires a same-model search argument'
                    )
                operand = operands[0]
                if (
                    operand.tag != 'value'
                    or set(operand.attrib) != {'eval'}
                ):
                    raise ValueError(
                        'installation search requires one literal-evaluable domain'
                    )
                raw_domain = operand.get('eval')
                if not isinstance(raw_domain, str) or not raw_domain.strip():
                    raise ValueError(
                        'native reference expression must be nonempty'
                    )
                domain_tree = ast.parse(raw_domain, mode='eval')
                allowed_nodes = (
                    ast.Expression,
                    ast.List,
                    ast.Tuple,
                    ast.Constant,
                    ast.Call,
                    ast.Name,
                    ast.Load,
                )
                if any(
                    not isinstance(item, allowed_nodes)
                    for item in ast.walk(domain_tree)
                ):
                    raise ValueError(
                        'unsupported native reference expression'
                    )
                for item in ast.walk(domain_tree):
                    if (
                        isinstance(item, ast.Name)
                        and item.id != 'ref'
                    ):
                        raise ValueError(
                            'unsupported native reference name'
                        )
                    if not isinstance(item, ast.Call):
                        continue
                    if (
                        not isinstance(item.func, ast.Name)
                        or item.func.id != 'ref'
                        or len(item.args) != 1
                        or item.keywords
                        or not isinstance(item.args[0], ast.Constant)
                        or not isinstance(item.args[0].value, str)
                    ):
                        raise ValueError(
                            'native reference call requires one XML-ID string'
                        )
                if len(operands) == 2:
                    context = operands[1]
                    if (
                        context.tag != 'value'
                        or set(context.attrib) != {'name', 'eval'}
                        or context.get('name') != 'context'
                        or ast.literal_eval(context.get('eval'))
                        != {
                            'active_test': False,
                            'ir.ui.menu.full_list': True,
                        }
                    ):
                        raise ValueError(
                            'installation search context is not registered'
                        )
                    arguments.append(
                        'search:'
                        + raw_domain
                        + ';context:'
                        + context.get('eval')
                    )
                else:
                    arguments.append('search:' + raw_domain)
            else:
                if (
                    argument.tag != 'value'
                    or not (
                        set(argument.attrib) == {'eval'}
                        or (
                            not argument.attrib
                            and argument.text is not None
                        )
                    )
                ):
                    raise ValueError(
                        'installation function requires literal fact arguments'
                    )
                if argument.get('eval') is not None:
                    ast.literal_eval(argument.get('eval'))
                    arguments.append('eval:' + argument.get('eval'))
                else:
                    arguments.append('text:' + argument.text)
        if model == 'ir.model.data':
            domain = ast.literal_eval(values[0][0].get('eval'))
            changes = ast.literal_eval(values[1].get('eval'))
            if (
                path != f'addons/{CONFIG_MODULE}/views/menu_product_contract_completion_v1.xml'
                or len(values[0]) != 1
                or changes != {'noupdate': False}
                or changes['noupdate'] is not False
            ):
                raise ValueError('unsupported native menu XMLID reload')
            _menu_reload_names(domain)
        declarations.append({
            'model': model,
            'name': name,
            'argument_count': len(values),
            'arguments': arguments,
            'identity': (
                [model, name, arguments[0]]
                if (model, name) == ('ir.config_parameter', 'set_param')
                else [model, name]
            ),
        })
    if not declarations:
        raise ValueError(
            'zero registered installation fact functions: ' + path
        )
    return declarations


WIDGET_CONFIGURATION_MODELS = {
    "ir.ui.menu", "ir.ui.view", "ir.actions.act_window",
    "ir.actions.act_window.view", "ui.business.config.contract",
}


def native_widget_impact(configuration_scope, selected, *, root=ROOT, base="", head="WORKTREE"):
    """Resolve affected native widget declarations through each Odoo manifest."""
    paths = set(path for path in selected if path.endswith((".xml", "/__manifest__.py")))
    impact = dict((configuration_scope or {}).get("native_widget_impact") or {})
    mapped_paths = set((configuration_scope or {}).get("paths") or ())
    if (configuration_scope or {}).get("unresolved_fact_scope"):
        mapped_paths.clear()
    records = {tuple(record) for record in impact.get("records", ())}
    expand = impact.get("expand")
    if not paths:
        return configuration_scope

    def read(path, revision):
        if revision == "WORKTREE":
            return (root / path).read_text(encoding="utf-8")
        return _git(root, "show", f"{revision}:{path}")

    def ordered_data(path, revision):
        if not SHA.fullmatch(revision or "") and revision != "WORKTREE":
            raise ValueError("installation baseline is unavailable")
        # Only a successful baseline tree lookup can establish a new manifest.
        if (revision == base and path in paths and revision != "WORKTREE"
                and not _git(root, "ls-tree", "-z", revision, "--", path)):
            return ()
        result = ast.literal_eval(read(path, revision)).get("data", ())
        if not isinstance(result, (list, tuple)) or not all(isinstance(item, str) for item in result):
            raise ValueError("invalid installation data")
        if len(set(result)) != len(result):
            raise ValueError("ambiguous installation load order")
        return result

    def inspect_xml(path, revision):
        identities = set()
        pending = [ElementTree.fromstring(read(path, revision))]
        while pending:
            node = pending.pop()
            if node.tag in {"odoo", "openerp", "data"}:
                pending.extend(node)
            elif node.tag in {"record", "menuitem"}:
                model = "ir.ui.menu" if node.tag == "menuitem" else node.get("model")
                if model in WIDGET_CONFIGURATION_MODELS:
                    identity = node.get("id")
                    if not identity:
                        raise ValueError("native widget declaration has no XML identity")
                    identities.add((identity if "." in identity else f"{path.split('/')[1]}.{identity}", model))
            elif node.tag in {"delete", "function"}:
                if (node.get("model") in WIDGET_CONFIGURATION_MODELS
                        or path in INITIALIZATION_PATHS):
                    raise ValueError("unmapped widget installation operation")
        return identities

    for module in sorted({path.rsplit("/", 1)[0] if path.endswith("/__manifest__.py")
                          else "/".join(path.split("/")[:2]) for path in paths}):
        manifest = f"{module}/__manifest__.py"
        try:
            before, after = ordered_data(manifest, base), ordered_data(manifest, head)
            before_set, after_set = set(before), set(after)
            shared = before_set & after_set
            old_order = [item for item in before if item in shared]
            new_order = [item for item in after if item in shared]
            moved = {item for index, item in enumerate(new_order) if item != old_order[index]}
            changed_installation = (before_set ^ after_set) | moved
            for relative in sorted(before_set | after_set):
                path = f"{module}/{relative}"
                if not relative.endswith(".xml"):
                    continue
                if relative not in changed_installation and (path not in paths or path in mapped_paths):
                    continue
                if relative in after_set:
                    current = inspect_xml(path, head)
                    records.update(current)
                    if relative in before_set and path in paths and path not in mapped_paths:
                        if inspect_xml(path, base) - current:
                            expand = expand or "removed_native_widget_declaration"
                else:
                    removed = inspect_xml(path, base)
                    if removed:
                        records.update(removed)
                        expand = expand or "removed_native_widget_installation"
        except (AttributeError, TypeError, SyntaxError, ValueError, OSError,
                subprocess.CalledProcessError, ElementTree.ParseError):
            expand = expand or "unmapped_native_configuration"

    if not (records or impact.get("menus") or expand):
        return configuration_scope
    if records:
        impact["records"] = [list(record) for record in sorted(records)]
    if expand:
        impact["expand"] = expand
    scope = configuration_scope or {
        "widget_only": True,
        "module": CONFIG_MODULE,
        "target": CONFIG_TARGET,
        "selector": CONFIG_TEST_SELECTOR,
        "selectors": [CONFIG_TEST_SELECTOR],
        "paths": sorted(paths),
    }
    return {**scope, "native_widget_impact": impact}


def _widget_entry_changes(before, after):
    def entries(text):
        value = ElementTree.fromstring(text).find(
            ".//function[@name='sync_construction_menu_product_policies']/value"
        )
        rows = ast.literal_eval(value.get("eval"))["entries"]
        keyed = {row["menu_xmlid"]: row for row in rows}
        if len(rows) != len(keyed):
            raise ValueError("duplicate formal entry identity")
        return keyed

    baseline, candidate = entries(before), entries(after)
    return sorted(key for key, row in candidate.items() if baseline.get(key) != row)


def native_configuration_scope(paths, *, root=ROOT, base='', head='WORKTREE'):
    """Narrow only native configuration with an installed-fact test carrier.

    Configuration values, including permission data, are facts. This proof
    binds their installed result carrier; it never schedules mechanism regressions.
    """
    paths = sorted(set(paths))
    manifest_path = f'addons/{CONFIG_MODULE}/__manifest__.py'
    candidates = [
        path for path in paths
        if path == manifest_path or CONFIGURATION_PATH.fullmatch(path)
    ]
    if not candidates or not SHA.fullmatch(base or ''):
        return None
    assessment = assess(candidates, root=root, base=base, head=head)
    if assessment['mechanism_changed']:
        return None
    configuration_artifacts = set(
        assessment.get('configuration_artifacts') or ()
    )
    manifest_changed = manifest_path in candidates
    product = [path for path in candidates if path != manifest_path]
    if not product:
        return None

    def unresolved(reason):
        # Missing result mapping is a bounded fact-evidence gap, not evidence
        # that the generation or execution mechanism changed.
        return {'module': CONFIG_MODULE, 'target': CONFIG_TARGET,
                'test_path': CONFIG_TEST_PATH,
                'selector': CONFIG_TEST_SELECTOR,
                'selectors': [CONFIG_TEST_SELECTOR],
                'paths': product,
                'base': base, 'head': head, 'unresolved_fact_scope': reason,
                'evidence_obligations': ['database_installation', 'installed_facts_to_generated_contract'],
                'reason': 'configuration_result_mapping_required'}

    def source_bytes(path, revision):
        if revision == 'WORKTREE':
            file = root / path
            if file.is_symlink():
                raise ValueError('symlink configuration')
            return file.read_bytes()
        return subprocess.run(
            ['git', 'show', f'{revision}:{path}'],
            cwd=root,
            check=True,
            capture_output=True,
        ).stdout

    def source(path, revision):
        return source_bytes(path, revision).decode('utf-8')

    def action_group_owner(identity, declared):
        """Resolve an exact surviving replacement for a withdrawn group overlay."""
        owners = []
        expected_id = identity.removeprefix(f'{CONFIG_MODULE}.')
        for relative in declared:
            if not relative.endswith('.xml'):
                continue
            owner = f'addons/{CONFIG_MODULE}/{relative}'
            tree = ElementTree.fromstring(source(owner, head))
            for container in (tree, *tree.iter('data')):
                for node in container:
                    if (
                        node.tag != 'record'
                        or (node.get('id') or '').removeprefix(f'{CONFIG_MODULE}.') != expected_id
                    ):
                        continue
                    groups = node.find("field[@name='groups_id']")
                    if (
                        node.get('model') != 'ir.actions.act_window'
                        or node.find("field[@name='res_model']") is None
                        or groups is None
                        or not re.fullmatch(
                            r'\s*\[\s*\(\s*6\s*,\s*0\s*,\s*\[[^\[\]]*\]\s*\)\s*\]\s*',
                            groups.get('eval', ''),
                        )
                        or container.get('noupdate', tree.get('noupdate', '0')).lower()
                        not in ('0', 'false', 'no', 'n', 'f')
                    ):
                        return None
                    owners.append((owner, node.get('id')))
        return owners[0] if len(owners) == 1 else None

    def configuration(text, previous_text=None):
        tree = ElementTree.fromstring(text)
        previous_menus = {
            node.get('id'): {key: value for key, value in node.attrib.items() if key != 'groups'}
            for node in ElementTree.fromstring(previous_text or text).iter('menuitem')
        }
        if tree.tag != 'odoo':
            raise ValueError('not a native configuration document')
        records, deletions, functions, security = [], [], [], []
        def walk(node):
            if node.tag in ('odoo', 'data'):
                children = list(node)
                for index, child in enumerate(children):
                    if child.tag == 'function' and child.get('model') == 'ir.model.data':
                        search = child.find('function/value')
                        if search is None:
                            raise ValueError('native menu XMLID reload requires a literal search')
                        menu_ids = _menu_reload_names(ast.literal_eval(search.get('eval')))
                        adjacent = children[index + 1:index + 1 + len(menu_ids)]
                        if (
                            (node is not tree and node not in tree.findall('data'))
                            or node.get('noupdate', tree.get('noupdate', '0')).lower()
                            not in ('0', 'false', 'no', 'n', 'f')
                            or [declaration.get('id') for declaration in adjacent] != menu_ids
                        ):
                            raise ValueError('menu XMLID reload requires its adjacent groups-only declaration')
                        for menu_id, declaration in zip(menu_ids, adjacent):
                            groups_only_record = (
                                declaration.tag == 'record'
                                and declaration.attrib == {'id': menu_id, 'model': 'ir.ui.menu'}
                                and len(declaration) == 1 and declaration[0].tag == 'field'
                                and set(declaration[0].attrib) == {'name', 'eval'}
                                and declaration[0].get('name') == 'groups_id'
                            )
                            unchanged_menu = (
                                declaration.tag == 'menuitem'
                                and not len(declaration) and bool(declaration.get('groups'))
                                and {
                                    key: value for key, value in declaration.attrib.items() if key != 'groups'
                                } == previous_menus.get(menu_id)
                            )
                            if (
                                not (groups_only_record or unchanged_menu)
                                or sum(1 for entry in tree.iter() if entry.tag in ('record', 'menuitem')
                                       and entry.get('id') == menu_id) != 1
                            ):
                                raise ValueError('menu XMLID reload requires its adjacent groups-only declaration')
                    walk(child)
            elif node.tag == 'record' and node.get('model') in NATIVE_MODELS and node.get('id'):
                records.append((node.get('id'), node.get('model')))
                for field in node:
                    if field.tag != 'field':
                        raise ValueError('non-declarative record command')
                    if field.get('name') in ('groups_id', 'groups', 'domain', 'context'):
                        security.append((node.get('id'), ElementTree.tostring(field, encoding='unicode')))
                for element in node.iter():
                    for attribute in ('groups', 'domain', 'context'):
                        if element.get(attribute) is not None:
                            security.append((node.get('id'), element.tag, element.get('name', ''), attribute, element.get(attribute)))
            elif node.tag == 'menuitem' and node.get('id'):
                records.append((node.get('id'), 'ir.ui.menu'))
                if node.get('groups') is not None:
                    security.append((node.get('id'), node.get('groups')))
            elif node.tag == 'delete':
                if (
                    set(node.attrib) != {'model', 'search'}
                    or node.get('model') != 'ir.ui.menu'
                    or list(node)
                ):
                    raise ValueError(
                        'native delete requires one supported model and search'
                    )
                raw_domain = node.get('search')
                if not isinstance(raw_domain, str) or not raw_domain.strip():
                    raise ValueError(
                        'native reference expression must be nonempty'
                    )
                domain_tree = ast.parse(raw_domain, mode='eval')
                allowed_nodes = (
                    ast.Expression,
                    ast.List,
                    ast.Tuple,
                    ast.Constant,
                    ast.Call,
                    ast.Name,
                    ast.Load,
                )
                if any(
                    not isinstance(item, allowed_nodes)
                    for item in ast.walk(domain_tree)
                ):
                    raise ValueError(
                        'unsupported native reference expression'
                    )
                for item in ast.walk(domain_tree):
                    if (
                        isinstance(item, ast.Name)
                        and item.id != 'ref'
                    ):
                        raise ValueError(
                            'unsupported native reference name'
                        )
                    if not isinstance(item, ast.Call):
                        continue
                    if (
                        not isinstance(item.func, ast.Name)
                        or item.func.id != 'ref'
                        or len(item.args) != 1
                        or item.keywords
                        or not isinstance(item.args[0], ast.Constant)
                        or not isinstance(item.args[0].value, str)
                    ):
                        raise ValueError(
                            'native reference call requires one XML-ID string'
                        )
                deletions.append({
                    'model': node.get('model'),
                    'search': node.get('search'),
                })
            elif node.tag == 'function':
                fragment = ElementTree.fromstring(
                    '<odoo><data>'
                    + ElementTree.tostring(node, encoding='unicode')
                    + '</data></odoo>'
                )
                functions.extend(
                    initialization_function_declarations(
                        path,
                        ElementTree.tostring(
                            fragment,
                            encoding='unicode',
                        ),
                    )
                )
            else:
                raise ValueError('outside native configuration facts')
        walk(tree)
        if not records and not deletions and not functions:
            raise ValueError('zero native configuration facts')
        return records, deletions, functions, security

    try:
        records = {}
        deletions = {}
        retired_acls = {}
        restored_action_groups = {}
        changed_values = {}
        authorization_paths = []
        def values(text, *, allow_native_update=False):
            result = {}
            declarations = {}
            for node in ElementTree.fromstring(text).iter():
                if node.tag not in ('record', 'menuitem'):
                    continue
                identity = node.get('id')
                if not identity:
                    continue
                if node.tag == 'menuitem':
                    declaration = 'ir.ui.menu'
                    fields = {key: value for key, value in node.attrib.items() if key != 'id'}
                else:
                    declaration = node.get('model')
                    fields = {field.get('name'): ElementTree.tostring(field, encoding='unicode') for field in node}
                if identity in result and not allow_native_update:
                    raise ValueError('repeated declaration requires separate reconciliation')
                if identity in result and declarations[identity] != declaration:
                    raise ValueError('conflicting repeated declaration requires separate reconciliation')
                result.setdefault(identity, {}).update(fields)
                declarations[identity] = declaration
            return result
        manifest_path = f'addons/{CONFIG_MODULE}/__manifest__.py'
        old_manifest_source = source(manifest_path, base)
        manifest_source = source(manifest_path, head)
        if old_manifest_source != manifest_source and not manifest_data_only(old_manifest_source, manifest_source):
            return None
        if manifest_changed and not product:
            return unresolved('manifest data load order requires installed-result mapping')
        declared = ast.literal_eval(manifest_source).get('data', [])
        previously_declared = ast.literal_eval(old_manifest_source).get('data', [])
        installed_product = []
        for path in product:
            relative = path.split(f'addons/{CONFIG_MODULE}/', 1)[1]
            if relative in declared:
                installed_product.append(path)
                continue
            if path.endswith('.json') and path in configuration_artifacts:
                continue
            return unresolved('configuration loader is not registered in manifest data')
        if not installed_product:
            return None
        product = installed_product
        if any(path.endswith('.json') for path in product):
            return unresolved(
                'disk JSON is not effective fact authority; bind installed database facts'
            )
        shadowed_document_cache = {}
        initialization_paths = [
            path for path in product if path in INITIALIZATION_PATHS
        ]
        regular_paths = [
            path for path in product if path not in INITIALIZATION_PATHS
        ]
        initialization_functions = {}
        widget_menus = set()
        widget_expand = ""
        for path in initialization_paths:
            old_declarations = initialization_function_declarations(
                path,
                source(path, base),
            )
            declarations = initialization_function_declarations(
                path,
                source(path, head),
            )
            old_identities = Counter(
                tuple(row['identity']) for row in old_declarations
            )
            new_identities = Counter(
                tuple(row['identity']) for row in declarations
            )
            if old_identities - new_identities:
                return unresolved(
                    'removed initialization fact function requires '
                    'explicit presence/absence mapping: '
                    + path
                )
            initialization_functions[path] = declarations
            if path.endswith("/product_policy_menu_sync.xml"):
                try:
                    widget_menus.update(_widget_entry_changes(source(path, base), source(path, head)))
                except (AttributeError, KeyError, OSError, ValueError, SyntaxError,
                        subprocess.CalledProcessError, ElementTree.ParseError):
                    widget_expand = "unmapped_product_entry_declarations"

        for path in regular_paths:
            new_text = native_configuration_xml(path, source(path, head))
            relative = path.removeprefix(f'addons/{CONFIG_MODULE}/')
            if relative in previously_declared:
                old_text = native_configuration_xml(path, source(path, base))
                (
                    old_records,
                    _old_deletions,
                    old_functions,
                    old_security,
                ) = configuration(old_text)
            else:
                old_text = '<odoo/>'
                old_records, _old_deletions, old_functions, old_security = (
                    [],
                    [],
                    [],
                    [],
                )
            (
                new_records,
                new_deletions,
                new_functions,
                new_security,
            ) = configuration(new_text, old_text)
            old_function_identities = Counter(
                tuple(row['identity']) for row in old_functions
            )
            new_function_identities = Counter(
                tuple(row['identity']) for row in new_functions
            )
            if old_function_identities - new_function_identities:
                return unresolved(
                    'removed configuration fact function requires '
                    'explicit presence/absence mapping: '
                    + path
                )
            if new_functions:
                initialization_functions[path] = new_functions
            reloaded_menu_groups = any(
                function['model'] == 'ir.model.data' for function in new_functions
            )
            if reloaded_menu_groups or old_security != new_security or (path.endswith('.csv') and old_text != new_text):
                authorization_paths.append(path)
            records[path] = [list(record) for record in new_records]
            deletions[path] = new_deletions
            allow_native_update = path.endswith('.xml')
            before = values(old_text, allow_native_update=allow_native_update)
            after = values(new_text, allow_native_update=allow_native_update)
            for identity, model in sorted(set(old_records) - set(new_records)):
                fields = before[identity]
                retained = False
                if relative in declared and relative in previously_declared:
                    head_index = declared.index(relative)
                    base_index = previously_declared.index(relative)
                    for later in declared[head_index + 1:]:
                        if (
                            not later.endswith('.xml')
                            or later not in previously_declared
                            or previously_declared.index(later) <= base_index
                        ):
                            continue
                        if later not in shadowed_document_cache:
                            later_path = f'addons/{CONFIG_MODULE}/{later}'
                            text = source(later_path, head)
                            later_records = []
                            for node in ElementTree.fromstring(text).iter():
                                if node.tag == "menuitem" and node.get("id"):
                                    later_records.append(
                                        (node.get("id"), "ir.ui.menu")
                                    )
                                elif (
                                    node.tag == "record"
                                    and node.get("id")
                                    and node.get("model")
                                ):
                                    later_records.append(
                                        (node.get("id"), node.get("model"))
                                    )
                            shadowed_document_cache[later] = (
                                set(later_records),
                                values(text, allow_native_update=True),
                            )
                        later_records, later_values = shadowed_document_cache[later]
                        later_fields = set(later_values.get(identity, {}))
                        shadowed_fields = set(fields)
                        if (
                            identity
                            and model == "ir.ui.menu"
                            and shadowed_fields & {"groups", "groups_id"}
                            and later_fields & {"groups", "groups_id"}
                        ):
                            shadowed_fields -= {"groups", "groups_id"}
                        if (
                            (identity, model) in later_records
                            and shadowed_fields <= later_fields
                        ):
                            retained = True
                            break
                if retained:
                    continue
                if path.endswith('/security/ir.model.access.csv') and model == 'ir.model.access':
                    retired_acls.setdefault(path, []).append({
                        'identity': identity,
                        'model_ref': ElementTree.fromstring(fields['model_id']).get('ref'),
                        'group_ref': ElementTree.fromstring(fields['group_id']).get('ref'),
                    })
                    continue
                owner = action_group_owner(identity, declared) if (
                    model == 'ir.actions.act_window' and set(fields) == {'groups_id'}
                ) else None
                if not owner:
                    return unresolved('record lifecycle requires explicit presence/absence mapping: ' + path)
                owner_path, owner_identity = owner
                restored_action_groups.setdefault(path, []).append({
                    'identity': identity,
                    'owner_path': owner_path,
                    'owner_identity': owner_identity,
                    'owner_sha256': hashlib.sha256(source_bytes(owner_path, head)).hexdigest(),
                })
            changed_values[path] = {}
            for identity, fields in after.items():
                if set(before.get(identity, {})) - set(fields):
                    return unresolved('removed field declaration requires installed-value mapping: ' + path)
                changed_values[path][identity] = {
                    name: value for name, value in fields.items() if before.get(identity, {}).get(name) != value}
            if path.endswith('.csv') and old_text != new_text:
                records[path] = [record for record in records[path] if changed_values[path][record[0]]]

    except (ValueError, OSError, subprocess.CalledProcessError, ElementTree.ParseError, SyntaxError) as exc:
        return unresolved(type(exc).__name__ + ': ' + str(exc))
    widget_impact = {
        "menus": sorted(widget_menus),
        "records": [list(record) for record in sorted({
            (identity, model)
            for path, identities in records.items()
            for identity, model in identities
            if changed_values[path].get(identity)
            and model in WIDGET_CONFIGURATION_MODELS
        })],
        "expand": widget_expand,
    }
    return {
        'module': CONFIG_MODULE,
        'target': CONFIG_TARGET,
        'test_path': CONFIG_TEST_PATH,
        'selector': CONFIG_TEST_SELECTOR,
        'selectors': [CONFIG_TEST_SELECTOR],
        'paths': product,
        'initialization_paths': initialization_paths,
        'initialization_functions': initialization_functions,
        'record_identities': records,
        'deletions': deletions,
        'retired_acls': retired_acls,
        'restored_action_groups': restored_action_groups,
        'base': base,
        'head': head,
        'changed_values': changed_values,
        **({"native_widget_impact": widget_impact} if any(widget_impact.values()) else {}),
        'source_sha256': {
            p: hashlib.sha256(source_bytes(p, head)).hexdigest()
            for p in product
        },
        'authorization_paths': authorization_paths,
        'evidence_obligations': ['database_installation', 'installed_facts_to_generated_contract'],
        'reason': 'native_configuration_facts_with_locked_mechanism',
    }


def _matches(path, patterns):
    return any(fnmatch.fnmatchcase(path, pattern) for pattern in patterns)


def _git(root, *args):
    return subprocess.run(['git', *args], cwd=root, check=True,
                          capture_output=True, text=True).stdout


def manifest_data_only(old, new):
    try:
        before, after = ast.literal_eval(old), ast.literal_eval(new)
        if not isinstance(before, dict) or not isinstance(after, dict):
            return False
        for value in (before.get('data', []), after.get('data', [])):
            if not isinstance(value, list) or any(not isinstance(p, str) or not p.endswith(('.xml', '.csv', '.json')) for p in value):
                return False
        return (before != after and {k: v for k, v in before.items() if k != 'data'}
                == {k: v for k, v in after.items() if k != 'data'})
    except (SyntaxError, ValueError):
        return False


def style_only(old: str, new: str) -> bool:
    """Prove only terminal Vue style bodies changed, with identical attributes.

    Deliberately conservative: no SFC rewrite, imports, bindings, new blocks or
    script/template changes can qualify. A real frontend build still validates CSS.
    """
    def split(source):
        start = re.search(r'(?m)^<style(?:\s[^<>]*)?>', source)
        if not start:
            return None
        prefix, suffix = source[:start.start()], source[start.start():]
        # A fake tag inside script/template cannot consume the real closing tag.
        blocks = re.findall(r'(<style(?:\s[^<>]*)?>)([\s\S]*?)(</style>)(\s*)', suffix)
        if not blocks or ''.join(''.join(block) for block in blocks) != suffix:
            return None
        if any(re.search(r'</?(?:script|template|style)\b|v-bind\s*\(|@(?:import|use|forward)\b', body, re.I)
               for _, body, _, _ in blocks):
            return None
        return prefix, tuple((opening, closing, whitespace) for opening, _, closing, whitespace in blocks)
    before, after = split(old), split(new)
    return old != new and before is not None and before == after


@lru_cache(maxsize=8)
def mechanism_source_scopes(root=ROOT):
    """Resolve declared mechanism ownership to concrete source paths.

    An import does not transfer the whole imported module's responsibilities:
    generation may import a read helper from a module that also offers writes.
    Keep generation and dispatch ownership explicit, with shared dependencies
    declared separately. Configuration files never enter either source scope.
    """
    policy = json.loads((ROOT / POLICY).read_text())
    inventory = json.loads((ROOT / policy['inventory']).read_text())
    generation = {p for name, group in inventory['groups'].items()
                  if name != 'request_and_identity' for p in group}
    dispatch = set(inventory['groups'].get('request_and_identity', []))
    # Reuse the existing assembly cache's explicit input registry, rather than
    # duplicating a broad smart_core directory guess in CI.
    assignments = {}
    def literal(node):
        if isinstance(node, ast.Name):
            return assignments[node.id]
        if isinstance(node, (ast.Tuple, ast.List)):
            return [literal(item) for item in node.elts]
        return ast.literal_eval(node)
    for node in ast.parse((ROOT / policy['generation_input_manifest']).read_text()).body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            try:
                assignments[node.targets[0].id] = literal(node.value)
            except (ValueError, KeyError, TypeError):
                pass
    generation.update(assignments['ASSEMBLED_CACHE_INPUTS'])
    shared = policy['factors'].get('shared_mechanism_dependencies', [])
    generation.update(shared)
    dispatch.update(shared)
    for owner, paths in (('generation_and_resolution', generation), ('runtime_dispatch', dispatch)):
        for pattern in policy['factors'].get(owner, []):
            paths.update(str(p.relative_to(root)) for p in root.glob(pattern) if p.is_file())
            if not any(token in pattern for token in ('*', '?', '[')):
                paths.add(pattern)
    return {'contract_generation': generation, 'runtime_dispatch': dispatch}


def assess(paths, *, root=ROOT, base='', head='', policy=None):
    paths = tuple(paths)
    policy = policy or json.loads((ROOT / POLICY).read_text())
    if policy.get('schema') != 'contract-mechanism-impact/v1':
        raise ValueError('invalid contract mechanism impact policy')
    factors = {key: list(value) for key, value in policy['factors'].items()}
    inventory = json.loads((ROOT / policy['inventory']).read_text())
    source_scopes = mechanism_source_scopes()
    factors['registered_mechanisms'] = sorted(source_scopes['contract_generation'])
    factors['runtime_dispatch'] = sorted(source_scopes['runtime_dispatch'])
    hits, facts, presentation, other, unknown, assessment_inputs = {}, [], [], [], [], []
    artifacts = []
    proof = []
    for path in sorted(set(paths)):
        parsed = PurePosixPath(path)
        if not path or parsed.is_absolute() or '..' in parsed.parts or '\\' in path:
            unknown.append(path)
            continue
        matched = [name for name, patterns in factors.items() if _matches(path, patterns)]
        if "impact_policy" in matched:
            assessment_inputs.append(path)
            matched.remove("impact_policy")
        # Test changes affect validation, not production contractualization.
        if '/tests/' in path or Path(path).name.startswith('test_'):
            matched = []
        manifest_fact = False
        if path.endswith('/__manifest__.py') and SHA.fullmatch(base or '') and (SHA.fullmatch(head or '') or head == 'WORKTREE'):
            try:
                old = _git(root, 'show', f'{base}:{path}')
                if head == 'WORKTREE' and (root / path).is_symlink():
                    raise ValueError('symlink manifest')
                new = (root / path).read_text() if head == 'WORKTREE' else _git(root, 'show', f'{head}:{path}')
                manifest_fact = manifest_data_only(old, new)
            except (OSError, ValueError, subprocess.CalledProcessError):
                pass
            if manifest_fact:
                matched = []
                proof.append({'path': path, 'reason': 'manifest_data_list_only'})
        if matched and path.endswith('.vue') and SHA.fullmatch(base or '') and (SHA.fullmatch(head or '') or head == 'WORKTREE'):
            try:
                old = _git(root, 'show', f'{base}:{path}')
                if head == 'WORKTREE' and (root / path).is_symlink():
                    raise ValueError('symlink cannot prove presentation-only source')
                new = ((root / path).read_text() if head == 'WORKTREE'
                       else _git(root, 'show', f'{head}:{path}'))
            except (subprocess.CalledProcessError, OSError, ValueError):
                pass  # added/deleted/unreadable sources retain mechanism validation
            else:
                if style_only(old, new):
                    proof.append({'path': path, 'reason': 'identical_script_template_and_style_attributes'})
                    matched = []
        if 'runtime_dispatch' in matched:
            # Broad smart_core fallback patterns must not turn a dispatch-only
            # edit into a contract generation edit. Explicit generation inventory
            # membership still represents a genuine shared dependency.
            matched = [factor for factor in matched if factor != 'generation_and_resolution']
        if matched:
            hits[path] = matched
        elif manifest_fact or _matches(path, policy['configuration_patterns']):
            (artifacts if path.endswith('.json') else facts).append(path)
        elif _matches(path, policy['presentation_patterns']):
            presentation.append(path)
        else:
            other.append(path)
    # Verification-tool evolution owns its own tests. It does not turn
    # simultaneously edited configuration records into mechanism source code.
    changed = bool(hits or unknown)
    shared = {'runtime_dependencies', 'extension_wiring', 'shared_mechanism_dependencies'}
    generation = {'generation_and_resolution', 'registered_mechanisms', 'protocol_schema'}
    def influenced(factors):
        return bool(unknown or any(set(names) & factors for names in hits.values()))
    return {'schema': 'contract-mechanism-impact/v1', 'mechanism_changed': changed,
            'contract_generation_changed': influenced(generation | shared),
            'runtime_dispatch_changed': influenced({'runtime_dispatch', 'runtime_dependencies', 'shared_mechanism_dependencies'}),
            'frontend_interpretation_changed': influenced({'frontend_interpretation', 'protocol_schema', 'runtime_dependencies'}),
            'mechanism_evidence_status': 'affected_mechanism_only' if changed else 'reuse_confirmed_mechanism_baseline',
            'alignment': 'revalidation_required' if changed else 'inherited_locked_mechanism',
            'factor_hits': hits,
            'mechanism_source_scope': {key: sorted(value) for key, value in source_scopes.items()},
            'configuration_facts': facts, 'configuration_artifacts': artifacts,
            'frontend_presentation': presentation, 'other_changes': other,
            'unknown_paths': unknown, 'assessment_inputs': assessment_inputs,
            'semantic_proofs': proof, 'base': base, 'head': head,
            'tests_executed': False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base')
    parser.add_argument('--scope-json', default='')
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument('--configuration-test', action='store_true')
    modes.add_argument('--generation-baseline', action='store_true',
                       help='Explicitly rebuild the generation baseline and installed-fact proof')
    modes.add_argument('--field-test', action='store_true',
                       help='Prove changed field declarations through Contract V2 projection')
    parser.add_argument('--head', default='HEAD')
    parser.add_argument('--output')
    parser.add_argument('--worktree', action='store_true')
    args = parser.parse_args()
    if args.generation_baseline:
        raise SystemExit(subprocess.run(
            ['make', '--no-print-directory', 'verify.contract.generation.baseline'], cwd=ROOT).returncode)
    if args.configuration_test:
        if args.scope_json:
            try:
                scope = json.loads(args.scope_json)
            except ValueError as exc:
                raise SystemExit('invalid configuration fact scope JSON') from exc
        else:
            branch = _git(ROOT, 'branch', '--show-current').strip()
            bindings = json.loads((ROOT / '.agent/active-runs.json').read_text())
            run_path = bindings['branches'][branch]
            run = json.loads((ROOT / run_path).read_text())
            base = run['baseline_sha']
            paths = _git(ROOT, 'diff', '--name-only', '--no-renames', base).splitlines()
            paths += _git(ROOT, 'ls-files', '--others', '--exclude-standard').splitlines()
            scope = native_configuration_scope(paths, base=base, head='WORKTREE')
        if scope is None:
            raise SystemExit('configuration lane requires proven configuration-only scope; use owning targeted checks')
        closure = product_fact_closure_policy()
        env = dict(
            os.environ,
            SC_CONFIGURATION_FACT_SCOPE=encode_scope(
                json.dumps(scope, separators=(',', ':'))
            ),
        )
        try:
            status = _run_local_test_with_evidence(
                [
                    'make',
                    '--no-print-directory',
                    closure['target'],
                ],
                env,
                evidence_dir=os.environ.get('SC_CONFIGURATION_FACT_EVIDENCE_DIR'),
                expected_head=_git(ROOT, 'rev-parse', 'HEAD').strip(),
                expected_selectors=[closure['selector']],
                expected_configuration_scope=scope,
                expected_native_field_scope=None,
            )
        except (OSError, ValueError) as exc:
            print(f'[configuration.fact] BLOCKED {exc}', file=sys.stderr)
            raise SystemExit(2) from exc
        raise SystemExit(status)
    if args.field_test:
        if not args.scope_json:
            parser.error('--field-test requires --scope-json')
        try:
            scope = json.loads(args.scope_json)
        except ValueError as exc:
            raise SystemExit('invalid native field scope JSON') from exc
        if scope.get('schema_version') != 'native-model-field-scope/v1':
            raise SystemExit('invalid native field scope schema')
        if scope.get('mapping_status') != 'ready':
            raise SystemExit('native field projection mapping is blocked')
        modules = scope.get('modules')
        if not isinstance(modules, list) or not modules:
            raise SystemExit('invalid native field module scope')
        names = []
        for module_scope in modules:
            module = str(module_scope.get('module') or '')
            if (
                not re.fullmatch(r'[a-z][a-z0-9_]*', module)
                or not module_scope.get('fields')
                or module in names
            ):
                raise SystemExit('invalid native field module identity')
            names.append(module)
        closure = product_fact_closure_policy()
        expected_head = _git(ROOT, 'rev-parse', 'HEAD').strip()
        env = dict(
            os.environ,
            SC_NATIVE_FIELD_SCOPE=encode_scope(
                json.dumps(
                    scope,
                    separators=(',', ':'),
                )
            ),
        )
        evidence_root = os.environ.get('SC_NATIVE_FIELD_EVIDENCE_DIR')
        try:
            status = _run_local_test_with_evidence(
                [
                    'make',
                    '--no-print-directory',
                    closure['target'],
                ],
                env,
                evidence_dir=evidence_root,
                expected_head=expected_head,
                expected_selectors=[closure['selector']],
                expected_configuration_scope=None,
                expected_native_field_scope=scope,
            )
        except (OSError, ValueError) as exc:
            print(f'[native.field] BLOCKED: {exc}', file=sys.stderr)
            raise SystemExit(2) from exc
        if status:
            raise SystemExit(status)
        if os.environ.get('SC_NATIVE_FIELD_EVIDENCE_DIR'):
            evidence_root = Path(os.environ['SC_NATIVE_FIELD_EVIDENCE_DIR'])
            receipt_path = evidence_root / 'local-test-receipt.json'
            receipt = json.loads(receipt_path.read_text(encoding='utf-8'))
            (evidence_root / 'native-field-summary.json').write_text(
                json.dumps(
                    {
                        'schema_version': 'native-model-field-execution/v1',
                        'head': expected_head,
                        'target': closure['target'],
                        'test_module': CONFIG_MODULE,
                        'execution_count': 1,
                        'modules': names,
                        'cases': receipt['cases'],
                        'count': receipt['count'],
                        'receipt_sha256': hashlib.sha256(
                            receipt_path.read_bytes()
                        ).hexdigest(),
                        'execution_log_sha256': receipt['log_sha256'],
                    },
                    indent=2,
                    sort_keys=True,
                ) + '\n',
                encoding='utf-8',
            )
        raise SystemExit(0)
    if not args.base:
        parser.error('--base is required unless --configuration-test is used')
    base, head = (_git(ROOT, 'rev-parse', ref).strip() for ref in (args.base, args.head))
    # No rename suppression: both removed and introduced dependency identities matter.
    paths = _git(ROOT, 'diff', '--name-only', '--no-renames', base, *([] if args.worktree else [head])).splitlines()
    if args.worktree:
        paths += _git(ROOT, 'ls-files', '--others', '--exclude-standard').splitlines()
        head = 'WORKTREE'
    report = assess(paths, base=base, head=head)
    text = json.dumps(report, ensure_ascii=False, indent=2) + '\n'
    if args.output:
        path = Path(args.output)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    print(text, end='')


if __name__ == '__main__':
    main()
