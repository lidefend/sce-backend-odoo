import json
import runpy
import ast
import base64
import csv
import io
import os
from copy import deepcopy
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch
from xml.etree import ElementTree

from odoo import SUPERUSER_ID, fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests.common import TransactionCase, tagged
from odoo.tools import html2plaintext

from odoo.addons.smart_core.core.contract_version_negotiation import (
    WEB_CLIENT_CONTRACT_CAPABILITIES,
)
from odoo.addons.smart_core.handlers.ui_contract_v2 import UiContractV2Handler
from ..services.scenario_product_declarations import (
    DIRECT_CONFIGURATION_MENU_XMLIDS,
    DIRECT_PLATFORM_MENU_XMLIDS,
    DIRECT_WORKSPACE_MENU_XMLIDS,
)
from ..models.support.product_scenario import NAVIGATION_ENTRY_SCOPE_MARKER
from ..services.scenario_surface_projection import (
    _apply_scene_target_projection,
    project_authorized_nav_with_env,
    load_maintained_runtime_surface,
    runtime_menu_scope,
)
from odoo.addons.smart_construction_scene.services.business_scene_enablement import (
    business_key,
    business_states,
    filter_business_authority,
    location_business_enabled,
)


@tagged('post_install', '-at_install', 'sc_gate', 'scenario_direct_initialization')
class TestScenarioDirectInitialization(TransactionCase):
    """Run in local.test against installed declarations and isolated test records."""

    def test_installed_database_facts_match_contract(self):
        """Acceptance only: installed facts -> actual draft/published contracts."""
        from ..services.scenario_surface_projection import load_published_runtime_surface
        from ..services.role_catalog_contract import load_role_catalog_contract
        from ..services.role_surface_contract import load_role_surface_contract
        import os, json, hashlib
        scope = json.loads(os.environ.get('SC_CONFIGURATION_FACT_SCOPE') or '{}')
        if scope:
            self.assertFalse(scope.get('unresolved_fact_scope'), scope)
            self.assertEqual(scope['module'], 'smart_construction_core')
            root = Path(__file__).resolve().parents[1]
            for path in scope['paths']:
                relative = path.removeprefix('addons/smart_construction_core/')
                self.assertIn(relative, ('data/product_scenario_seed.xml', 'data/product_policy_menu_sync.xml'))
                self.assertEqual(hashlib.sha256((root / relative).read_bytes()).hexdigest(), scope['source_sha256'][path])
        self._assert_standard_approval_initialization_facts()
        self._assert_approval_reviewer_guard()
        self._assert_in_flight_approval_definition_stability()
        self._assert_company_scoped_approval_reviewers()
        self._assert_self_approval_is_blocked()
        self._assert_project_owner_approval_binding()
        self._assert_consecutive_definitions_split_without_live_reviews()
        self._assert_dynamic_reviewer_eligibility()
        self._assert_approval_configuration_save_semantics()
        self._assert_approval_configuration_diagnostics()
        self._assert_enterprise_initialization_domains()
        self._assert_enterprise_initialization_applicability()
        self._assert_consecutive_same_group_steps_coalesce()
        self._assert_consecutive_reviewers_are_distinct()
        self._assert_unified_variation_approval_coverage()
        self._assert_default_disabled_submission_flows()
        Dictionary = self.env['sc.dictionary'].sudo()
        expected_dictionaries = {
            'project_type': {
                'PT_BUILD': '房屋建筑工程',
                'PT_MUNICIPAL': '市政公用工程',
                'PT_ROAD': '公路工程',
                'PT_WATER': '水利水电工程',
                'PT_POWER': '电力工程',
                'PT_MEP': '机电安装工程',
                'PT_FITOUT': '装饰装修工程',
                'PT_LANDSCAPE': '园林绿化工程',
                'PT_OTHER': '其他工程',
            },
            'project_category': {
                'PROJECT_CATEGORY_DIRECT': '公司直营',
                'PROJECT_CATEGORY_JOINT': '联营项目',
            },
            'contract_type': {
                'BASE_CONTRACT_OUT': '收入合同',
                'BASE_CONTRACT_IN': '支出合同',
            },
            'contract_category': {
                'BASE_CONTRACT_BUILD': '施工合同',
                'CC_MATERIAL': '材料采购合同',
                'CC_LABOR': '劳务合同',
                'CC_MACHINE': '机械作业合同',
                'CC_RENT': '租赁合同',
                'CC_SUB': '专业分包合同',
                'CC_SERVICE': '技术服务合同',
                'CC_OTHER': '其他合同',
            },
            'expense_contract_category': {
                'material': '材料',
                'labor': '劳务',
                'machine': '机械',
                'rental': '租赁',
                'subcontract': '专业分包',
                'other': '其他',
            },
        }
        for dictionary_type, expected in expected_dictionaries.items():
            installed = Dictionary.search([('type', '=', dictionary_type)])
            self.assertEqual(
                {row.code: row.name for row in installed},
                expected,
                dictionary_type,
            )
            self.assertEqual(
                len(installed),
                len(expected),
                '%s contains duplicate facts' % dictionary_type,
            )
        self.assertFalse(Dictionary.search([
            ('type', '=', 'project_type'),
            ('code', '=', 'BASE_PROJECT_TYPE'),
        ]))
        self.assertFalse(Dictionary.search([
            ('type', '=', 'project_category'),
            ('code', '=', 'BASE_PROJECT_CATEGORY'),
        ]))
        self.assertFalse(Dictionary.search([
            ('type', 'in', ('project_type', 'project_category', 'contract_type', 'contract_category')),
            ('code', 'in', ('PT01', 'PT02', 'PT03', 'PC01', 'PC02', 'PC03', 'CT_OUT', 'CT_IN', 'CC01', 'CC02', 'CC03')),
        ]))
        Project = self.env['project.project'].sudo()
        self.assertEqual(
            Project._project_category_for_operation_strategy('direct').code,
            'PROJECT_CATEGORY_DIRECT',
        )
        self.assertEqual(
            Project._project_category_for_operation_strategy('joint').code,
            'PROJECT_CATEGORY_JOINT',
        )
        supplier_types = self.env['sc.supplier.type'].sudo().search([])
        self.assertEqual(
            {row.code: (row.name, row.sequence) for row in supplier_types},
            {
                'material': ('材料供应商', 10),
                'labor': ('劳务供应商', 20),
                'subcontract': ('分包单位', 30),
                'service': ('服务供应商', 40),
                'equipment': ('设备供应商', 50),
                'other': ('其他', 90),
            },
        )
        Data = self.env['ir.model.data'].sudo()

        def assert_xmlid_noupdate(xmlid, expected):
            module, name = xmlid.split('.', 1)
            row = Data.search([
                ('module', '=', module),
                ('name', '=', name),
            ], limit=1)
            self.assertTrue(row, xmlid)
            self.assertEqual(row.noupdate, expected, xmlid)

        assert_xmlid_noupdate(
            'smart_construction_core.dict_expense_contract_category_material',
            True,
        )
        settlement_stage_xmlids = (
            'dict_settlement_stage_plan',
            'dict_settlement_stage_declared',
            'dict_settlement_stage_preliminary',
            'dict_settlement_stage_first_review',
            'dict_settlement_stage_second_review',
            'dict_settlement_stage_final',
            'dict_settlement_stage_spot_check',
        )
        for name in settlement_stage_xmlids:
            assert_xmlid_noupdate(
                'smart_construction_core.%s' % name,
                False,
            )
        payment_term = self.env.ref(
            'smart_construction_core.account_payment_term_60days'
        )
        self.assertEqual(payment_term.name, '60 天内全额付款')
        self.assertEqual(
            html2plaintext(payment_term.note).strip(),
            '按单据计算基准日加 60 天，全额到期。',
        )
        self.assertEqual(len(payment_term.line_ids), 1)
        payment_line = payment_term.line_ids
        self.assertEqual(payment_line.value, 'percent')
        self.assertAlmostEqual(payment_line.value_amount, 100.0)
        self.assertEqual(payment_line.nb_days, 60)

        CostCode = self.env['project.cost.code'].sudo().with_context(active_test=False)
        parent_types = {
            'LAB': 'labor',
            'MAT': 'material',
            'MACH': 'machine',
            'SUB': 'subcontract',
            'OH': 'overhead',
            'MEAS': 'measure',
            'TAX': 'tax',
            'OTH': 'other',
        }
        child_codes = {
            'LAB-01': ('LAB', '自有作业人员人工'),
            'LAB-02': ('LAB', '零星用工'),
            'MAT-01': ('MAT', '钢材'),
            'MAT-02': ('MAT', '混凝土及制品'),
            'MAT-03': ('MAT', '砂石及胶凝材料'),
            'MAT-04': ('MAT', '安装材料'),
            'MAT-05': ('MAT', '装饰材料'),
            'MACH-01': ('MACH', '机械台班'),
            'MACH-02': ('MACH', '设备租用'),
            'MACH-03': ('MACH', '机械燃料及维修'),
            'SUB-01': ('SUB', '专业工程分包'),
            'SUB-02': ('SUB', '劳务分包'),
            'OH-01': ('OH', '管理人员薪酬'),
            'OH-02': ('OH', '办公及差旅'),
            'OH-03': ('OH', '项目后勤'),
            'MEAS-01': ('MEAS', '临时设施'),
            'MEAS-02': ('MEAS', '安全文明施工'),
            'MEAS-03': ('MEAS', '脚手架与支撑'),
            'TAX-01': ('TAX', '经企业确认计入项目成本的税金'),
            'OTH-01': ('OTH', '检验检测'),
            'OTH-02': ('OTH', '其他经确认支出'),
        }
        target_cost_codes = set(parent_types) | set(child_codes)
        installed_cost_codes = CostCode.search([
            ('code', 'in', sorted(target_cost_codes)),
        ])
        self.assertEqual(set(installed_cost_codes.mapped('code')), target_cost_codes)
        self.assertEqual(len(installed_cost_codes), 29)
        parents = {
            record.code: record
            for record in installed_cost_codes
            if record.code in parent_types
        }
        for code, cost_type in parent_types.items():
            record = parents[code]
            self.assertFalse(record.parent_id, code)
            self.assertEqual(record.type, cost_type, code)
        for code, (parent_code, name) in child_codes.items():
            record = installed_cost_codes.filtered(lambda row: row.code == code)
            self.assertEqual(record.name, name, code)
            self.assertEqual(record.parent_id, parents[parent_code], code)
            self.assertEqual(record.type, parents[parent_code].type, code)
        for code in ('MAT', 'MACH'):
            seeded = parents[code]
            resolved = CostCode._get_or_create_standard_code(
                code,
                seeded.name,
                seeded.type,
                seeded.note or '',
            )
            self.assertEqual(resolved, seeded, code)
            seeded.active = False
            reactivated = CostCode._get_or_create_standard_code(
                code,
                seeded.name,
                seeded.type,
                seeded.note or '',
            )
            self.assertEqual(reactivated, seeded, code)
            self.assertTrue(reactivated.active, code)
            assert_xmlid_noupdate(
                'smart_construction_core.cost_code_%s' % code.lower(),
                True,
            )

        base_group = self.env.ref('base.group_user')
        config_group = self.env.ref(
            'smart_construction_core.group_sc_cap_business_config_admin'
        )
        job_import_user = self.env['res.users'].sudo().with_context(
            no_reset_password=True,
        ).create({
            'name': 'INIT-DATA-04A job importer',
            'login': 'init_data_04a_job_importer',
            'email': 'init_data_04a_job_importer@example.invalid',
            'password': 'init-data-04a-job-importer-password',
            'company_id': self.env.company.id,
            'company_ids': [(6, 0, self.env.company.ids)],
            'groups_id': [(6, 0, [base_group.id, config_group.id])],
            'sc_runtime_user_managed': True,
        })
        Job = self.env['hr.job'].with_user(job_import_user).with_context(
            active_test=False,
            allowed_company_ids=self.env.company.ids,
        )
        self.assertFalse(Job.search([]))
        job_template_path = (
            Path(__file__).resolve().parents[1]
            / 'data/import_templates/sc_job_reference_template.csv'
        )
        with job_template_path.open(encoding='utf-8', newline='') as handle:
            job_template_rows = list(csv.DictReader(handle))
        self.assertEqual(len(job_template_rows), 32)
        self.assertEqual(list(job_template_rows[0]), [
            'sc_job_code',
            'name',
            'sc_responsibility',
            'sc_qualification',
        ])
        self.assertEqual(
            len({row['sc_job_code'] for row in job_template_rows}),
            32,
        )
        self.assertEqual(
            {row['sc_job_code'].split('-', 1)[0] for row in job_template_rows},
            {'GOV', 'OPS', 'PM', 'ENG', 'QAS', 'COM', 'SUP', 'FIN', 'HR'},
        )
        for row in job_template_rows:
            self.assertTrue(row['sc_job_code'])
            self.assertTrue(row['name'])
            self.assertGreater(len(row['sc_responsibility']), 50, row['sc_job_code'])
            self.assertGreater(len(row['sc_qualification']), 40, row['sc_job_code'])
            self.assertIn('建议具备', row['sc_qualification'])

        job_menu = self.env.ref(
            'smart_construction_core.menu_sc_product_job_management_v1'
        )
        job_action = self.env.ref(
            'smart_construction_core.action_sc_product_job_management_v1'
        )
        job_form = self.env.ref(
            'smart_construction_core.view_sc_product_job_form_v1'
        )
        self.assertTrue(job_menu.active)
        self.assertEqual(job_menu.action, job_action)
        self.assertEqual(job_action.res_model, 'hr.job')
        self.assertIn('tree', job_action.view_mode)
        self.assertIn('form', job_action.view_mode)
        self.assertEqual(job_form.model, 'hr.job')
        for field_name in (
            'sc_job_code',
            'name',
            'sc_responsibility',
            'sc_qualification',
            'department_id',
            'company_id',
        ):
            self.assertIn('name="%s"' % field_name, job_form.arch_db)
        job_contract_result = UiContractV2Handler(
            self.env,
            su_env=self.env['ir.model'].sudo().env,
        ).handle({
            'op': 'action_open',
            'model': 'hr.job',
            'action_id': job_action.id,
            'menu_id': job_menu.id,
            'scene_key': (
                'entry.smart_construction_core.'
                'menu_sc_product_job_management_v1'
            ),
            'view_type': 'form',
            'render_profile': 'create',
            'client_type': 'web_pc',
            'accepted_contract_versions': ['2.7.x'],
            'client_contract_capabilities': list(
                WEB_CLIENT_CONTRACT_CAPABILITIES
            ),
            'delivery_profile': 'full',
            'context': {'company_id': self.env.company.id},
        })
        job_contract_result = (
            job_contract_result.to_legacy_dict()
            if hasattr(job_contract_result, 'to_legacy_dict')
            else job_contract_result
        )
        self.assertTrue(
            job_contract_result.get('ok', True),
            job_contract_result.get('error'),
        )
        job_contract_fields = set()
        pending_nodes = list(
            job_contract_result['data']['layoutContract']['containerTree']
        )
        while pending_nodes:
            node = pending_nodes.pop()
            if node.get('type') == 'field':
                job_contract_fields.add(node.get('name'))
            pending_nodes.extend(node.get('children') or [])
        self.assertTrue({
            'sc_job_code',
            'name',
            'sc_responsibility',
            'sc_qualification',
            'department_id',
            'company_id',
        }.issubset(job_contract_fields))

        from odoo.addons.smart_core.handlers.api_data_import import (
            ApiDataImportHandler,
        )
        job_template_headers = list(job_template_rows[0])
        job_import_content = job_template_path.read_bytes()
        protected_models = (
            'hr.department',
            'hr.employee',
            'res.users',
            'res.groups',
            'sc.business.role',
            'sc.user.role.assignment',
        )
        protected_counts = {
            model_name: self.env[model_name].sudo().search_count([])
            for model_name in protected_models
        }
        self.env.flush_all()

        def import_jobs(idempotency_key):
            result = ApiDataImportHandler(
                env=Job.env,
                su_env=self.env,
                context={'allowed_company_ids': self.env.company.ids},
                payload={'params': {
                    'model': 'hr.job',
                    'phase': 'execute',
                    'file_name': job_template_path.name,
                    'file_type': 'text/csv',
                    'file': base64.b64encode(job_import_content).decode(),
                    'fields': job_template_headers,
                    'columns': job_template_headers,
                    'has_headers': True,
                    'idempotency_key': idempotency_key,
                    'request_id': idempotency_key,
                }},
            ).handle()
            self.assertTrue(result.get('ok'), result)
            return result

        imported_jobs_result = import_jobs(
            'import:v2:init-data-04a-job-template-1'
        )
        self.assertTrue(
            imported_jobs_result['data']['valid'],
            imported_jobs_result['data']['messages'],
        )
        self.assertEqual(
            imported_jobs_result['data']['imported_count'],
            32,
        )
        imported_jobs = Job.browse(imported_jobs_result['data']['ids'])
        self.assertEqual(
            set(imported_jobs.mapped('sc_job_code')),
            {row['sc_job_code'] for row in job_template_rows},
        )
        self.assertEqual(
            set(imported_jobs.mapped('company_id')),
            {self.env.company},
        )
        self.assertFalse(imported_jobs.mapped('department_id'))
        for row in job_template_rows:
            job = imported_jobs.filtered(
                lambda item: item.sc_job_code == row['sc_job_code']
            )
            self.assertEqual(job.name, row['name'])
            self.assertEqual(
                job.sc_responsibility,
                row['sc_responsibility'],
            )
            self.assertEqual(
                job.sc_qualification,
                row['sc_qualification'],
            )
        replay_jobs_result = import_jobs(
            'import:v2:init-data-04a-job-template-1'
        )
        self.assertTrue(replay_jobs_result['data']['idempotent_replay'])
        self.assertEqual(Job.search_count([]), 32)
        duplicate_jobs_result = import_jobs(
            'import:v2:init-data-04a-job-template-2'
        )
        self.assertFalse(duplicate_jobs_result['data']['valid'])
        self.assertEqual(duplicate_jobs_result['data']['imported_count'], 0)
        self.assertGreater(duplicate_jobs_result['data']['error_count'], 0)
        self.assertEqual(Job.search_count([]), 32)
        with self.assertRaises(AccessError):
            imported_jobs[0].unlink()
        for model_name, expected_count in protected_counts.items():
            self.assertEqual(
                self.env[model_name].sudo().search_count([]),
                expected_count,
                model_name,
            )

        material_categories = {
            'material_category_steel': '钢材',
            'material_category_concrete': '商品混凝土',
            'material_category_aggregate': '砂石及胶凝材料',
            'material_category_masonry': '砌筑材料',
            'material_category_waterproof': '防水材料',
            'material_category_plumbing': '给排水材料',
            'material_category_electrical': '电气材料',
            'material_category_finish': '装饰材料',
            'material_category_turnover': '周转材料',
            'material_category_sundry': '零星辅材',
        }
        categories = {}
        for xmlid, name in material_categories.items():
            category = self.env.ref('smart_construction_core.%s' % xmlid)
            self.assertEqual(category.name, name)
            assert_xmlid_noupdate(
                'smart_construction_core.%s' % xmlid,
                True,
            )
            categories[xmlid] = category
        MaterialCatalog = self.env['sc.material.catalog'].sudo()
        self.assertFalse(MaterialCatalog.with_context(active_test=False).search([]))
        template_path = (
            Path(__file__).resolve().parents[1]
            / 'data/import_templates/sc_material_catalog_reference_template.csv'
        )
        with template_path.open(encoding='utf-8', newline='') as handle:
            template_rows = list(csv.DictReader(handle))
        self.assertEqual(len(template_rows), 23)
        self.assertEqual(len({row['code'] for row in template_rows}), 23)
        self.assertEqual(
            {row['category_id/id'] for row in template_rows},
            {
                'smart_construction_core.%s' % xmlid
                for xmlid in material_categories
            },
        )
        self.assertEqual(
            {row['uom_id/id'] for row in template_rows},
            {
                'uom.product_uom_meter',
                'uom.uom_square_meter',
                'uom.product_uom_cubic_meter',
                'uom.product_uom_kgm',
                'uom.product_uom_ton',
            },
        )
        forbidden_template_fields = {
            'planned_price',
            'internal_price',
            'supplier_id',
            'vendor_id',
            'stock_qty',
            'brand',
        }
        self.assertFalse(forbidden_template_fields.intersection(template_rows[0]))
        for field_name, expected in {
            'code': 'CL-01-001',
            'name': '热轧带肋钢筋',
            'category_id/id': 'smart_construction_core.material_category_steel',
            'spec_model': 'HRB400E Φ16',
            'uom_id/id': 'uom.product_uom_ton',
        }.items():
            self.assertEqual(template_rows[0][field_name], expected)

        material_menu = self.env.ref(
            'smart_construction_core.menu_sc_material_catalog'
        )
        material_action = self.env.ref(
            'smart_construction_core.action_sc_material_product_template'
        )
        material_form = self.env.ref(
            'smart_construction_core.view_sc_material_catalog_form'
        )
        self.assertTrue(material_menu.active)
        self.assertEqual(material_menu.action, material_action)
        self.assertEqual(material_action.res_model, 'sc.material.catalog')
        self.assertIn('form', material_action.view_mode)
        self.assertEqual(material_form.model, 'sc.material.catalog')
        for field_name in (
            'code',
            'name',
            'spec_model',
            'category_id',
            'company_id',
            'uom_id',
            'uom_po_id',
            'product_id',
            'active',
        ):
            self.assertIn('name="%s"' % field_name, material_form.arch_db)
        from odoo.addons.smart_construction_scene.services.capability_scene_targets import (
            CAPABILITY_ENTRY_NATIVE_TARGETS,
            CAPABILITY_ENTRY_SCENE_MAP,
        )
        self.assertEqual(
            CAPABILITY_ENTRY_SCENE_MAP['material.catalog.open'],
            'material.catalog',
        )
        self.assertEqual(
            CAPABILITY_ENTRY_NATIVE_TARGETS['material.catalog.open']['menu_xmlid'],
            'smart_construction_core.menu_sc_material_catalog',
        )
        material_contract_result = UiContractV2Handler(
            self.env,
            su_env=self.env['ir.model'].sudo().env,
        ).handle({
            'op': 'action_open',
            'model': 'sc.material.catalog',
            'action_id': material_action.id,
            'menu_id': material_menu.id,
            'scene_key': (
                'entry.smart_construction_core.'
                'menu_sc_material_catalog'
            ),
            'view_type': 'form',
            'render_profile': 'create',
            'client_type': 'web_pc',
            'accepted_contract_versions': ['2.7.x'],
            'client_contract_capabilities': list(
                WEB_CLIENT_CONTRACT_CAPABILITIES
            ),
            'delivery_profile': 'full',
            'context': {'company_id': self.env.company.id},
        })
        material_contract_result = (
            material_contract_result.to_legacy_dict()
            if hasattr(material_contract_result, 'to_legacy_dict')
            else material_contract_result
        )
        self.assertTrue(
            material_contract_result.get('ok', True),
            material_contract_result.get('error'),
        )
        contract_fields = set()
        pending_nodes = list(
            material_contract_result['data']['layoutContract']['containerTree']
        )
        while pending_nodes:
            node = pending_nodes.pop()
            if node.get('type') == 'field':
                contract_fields.add(node.get('name'))
            pending_nodes.extend(node.get('children') or [])
        self.assertTrue({
            'code',
            'name',
            'spec_model',
            'category_id',
            'company_id',
            'uom_id',
            'uom_po_id',
            'product_id',
        }.issubset(contract_fields))

        from odoo.addons.smart_core.handlers.api_data_import import ApiDataImportHandler
        template_headers = list(template_rows[0])
        import_content = template_path.read_bytes()
        self.env.flush_all()

        def import_materials(idempotency_key):
            result = ApiDataImportHandler(
                env=MaterialCatalog.env,
                su_env=self.env,
                context={'allowed_company_ids': self.env.company.ids},
                payload={'params': {
                    'model': 'sc.material.catalog',
                    'phase': 'execute',
                    'file_name': template_path.name,
                    'file_type': 'text/csv',
                    'file': base64.b64encode(import_content).decode(),
                    'fields': template_headers,
                    'columns': template_headers,
                    'has_headers': True,
                    'idempotency_key': idempotency_key,
                    'request_id': idempotency_key,
                }},
            ).handle()
            self.assertTrue(result.get('ok'), result)
            self.assertTrue(result['data']['valid'], result['data']['messages'])
            self.assertEqual(result['data']['imported_count'], 23)
            return result

        imported = import_materials('import:v2:init-data-03-material-template-1')
        self.assertEqual(len(imported['data']['ids']), 23)
        imported_rows = MaterialCatalog.browse(imported['data']['ids'])
        self.assertEqual(set(imported_rows.mapped('code')), {
            row['code'] for row in template_rows
        })
        self.assertEqual(set(imported_rows.mapped('company_id')), {self.env.company})
        self.assertFalse(any(imported_rows.mapped('planned_price')))
        self.assertFalse(any(imported_rows.mapped('internal_price')))
        self.assertFalse(any(imported_rows.mapped('project_id')))
        for row in template_rows:
            material = imported_rows.filtered(lambda item: item.code == row['code'])
            self.assertEqual(material.name, row['name'])
            self.assertEqual(material.spec_model, row['spec_model'])
            self.assertEqual(material.uom_id, self.env.ref(row['uom_id/id']))
            self.assertEqual(
                material.category_id,
                self.env.ref(row['category_id/id']),
            )
            self.assertTrue(material.product_id)
            self.assertEqual(material.product_id.default_code, row['code'])
            self.assertEqual(material.product_id.company_id, self.env.company)
            self.assertEqual(material.product_id.categ_id, material.category_id)
            self.assertEqual(material.product_id.uom_id, material.uom_id)
            self.assertEqual(material.product_id.uom_po_id, material.uom_id)
            self.assertEqual(material.product_id.qty_available, 0.0)
            self.assertEqual(material.product_id.standard_price, 0.0)
        replay = import_materials('import:v2:init-data-03-material-template-1')
        self.assertTrue(replay['data']['idempotent_replay'])
        self.assertEqual(MaterialCatalog.search_count([]), 23)
        import_materials('import:v2:init-data-03-material-template-2')
        self.assertEqual(MaterialCatalog.search_count([]), 46)
        self.assertEqual(
            len(MaterialCatalog.search([]).mapped('product_id')),
            46,
        )

        cubic_meter = self.env.ref('uom.product_uom_cubic_meter')
        ton = self.env.ref('uom.product_uom_ton')
        kilogram = self.env.ref('uom.product_uom_kgm')
        first_material = MaterialCatalog.create({
            'code': 'TEST-MAT-C30',
            'name': '预拌混凝土',
            'category_id': categories['material_category_concrete'].id,
            'company_id': self.env.company.id,
            'spec_model': 'C30',
            'uom_id': cubic_meter.id,
        })
        second_material = MaterialCatalog.create({
            'code': 'TEST-MAT-C35',
            'name': '预拌混凝土',
            'category_id': categories['material_category_concrete'].id,
            'company_id': self.env.company.id,
            'spec_model': 'C35',
            'uom_id': cubic_meter.id,
        })
        self.assertIn('C30', first_material.display_name)
        self.assertIn('C35', second_material.display_name)
        self.assertNotEqual(first_material.display_name, second_material.display_name)
        self.assertNotEqual(first_material.product_id, second_material.product_id)
        self.assertEqual(first_material.product_id.uom_id, cubic_meter)
        self.assertEqual(first_material.product_id.uom_po_id, cubic_meter)
        material_project = self.env['project.project'].sudo().create({
            'name': 'Material plan unit propagation project',
        })
        material_plan = self.env['project.material.plan'].sudo().create({
            'project_id': material_project.id,
        })
        material_line = self.env['project.material.plan.line'].sudo().create({
            'plan_id': material_plan.id,
            'material_catalog_id': first_material.id,
            'quantity': 12.0,
        })
        self.assertEqual(material_line.material_catalog_id, first_material)
        self.assertEqual(material_line.spec_model, 'C30')
        self.assertEqual(material_line.product_id, first_material.product_id)
        self.assertEqual(material_line.uom_id, cubic_meter)
        rebar = MaterialCatalog.create({
            'code': 'TEST-MAT-REBAR16',
            'name': '热轧带肋钢筋',
            'category_id': categories['material_category_steel'].id,
            'company_id': self.env.company.id,
            'spec_model': 'HRB400E Φ16',
            'uom_id': ton.id,
        })
        material_line.write({
            'material_catalog_id': rebar.id,
            'spec': 'C30',
            'uom_id': cubic_meter.id,
        })
        self.assertEqual(material_line.spec_model, 'HRB400E Φ16')
        self.assertEqual(material_line.product_id, rebar.product_id)
        self.assertEqual(material_line.uom_id, ton)
        material_line.invalidate_recordset()
        self.assertEqual(material_line.material_catalog_id, rebar)
        self.assertEqual(material_line.spec_model, 'HRB400E Φ16')
        self.assertEqual(material_line.uom_id, ton)
        material_line.write({'quantity': 2.0})
        self.assertEqual(material_line.spec_model, 'HRB400E Φ16')
        self.assertEqual(material_line.uom_id, ton)
        material_line.write({'spec': '企业自定义规格'})
        self.assertEqual(material_line.spec_model, '企业自定义规格')
        with self.assertRaises(ValidationError):
            material_line.write({'uom_id': cubic_meter.id})

        concrete_plan = self.env['project.material.plan'].sudo().create({
            'project_id': material_project.id,
            'line_ids': [(0, 0, {
                'material_catalog_id': first_material.id,
                'quantity': 12.0,
            })],
        })
        concrete_line = concrete_plan.line_ids
        self.assertEqual(concrete_line.product_id, first_material.product_id)
        self.assertEqual(concrete_line.uom_id, cubic_meter)
        purchase_request = self.env['sc.material.purchase.request'].sudo().create(
            concrete_plan._prepare_purchase_request_vals()
        )
        self.assertEqual(purchase_request.line_ids.qty, 12.0)
        self.assertEqual(purchase_request.line_ids.product_id, first_material.product_id)
        self.assertEqual(purchase_request.line_ids.product_uom_id, cubic_meter)

        inbound = self.env['sc.material.inbound'].sudo().create({
            'project_id': material_project.id,
        })
        inbound_line = self.env['sc.material.inbound.line'].sudo().create({
            'inbound_id': inbound.id,
            'material_catalog_id': rebar.id,
            'product_uom_id': kilogram.id,
            'qty': 2000.0,
            'unit_price': 3.5,
        })
        self.assertEqual(inbound_line.product_id, rebar.product_id)
        self.assertEqual(inbound_line.product_uom_id, kilogram)
        self.assertAlmostEqual(
            kilogram._compute_quantity(2000.0, rebar.product_id.uom_id),
            2.0,
        )
        self.assertEqual(inbound_line.amount, 7000.0)

        rebar20 = MaterialCatalog.create({
            'code': 'TEST-MAT-REBAR20',
            'name': '热轧带肋钢筋',
            'category_id': categories['material_category_steel'].id,
            'company_id': self.env.company.id,
            'spec_model': 'HRB400E Φ20',
            'uom_id': ton.id,
        })
        self.assertNotEqual(rebar.product_id, rebar20.product_id)
        with self.assertRaises(ValidationError):
            material_line.write({'product_id': rebar20.product_id.id})

        rebar_kg = MaterialCatalog.create({
            'code': 'TEST-MAT-REBAR16-KG',
            'name': '热轧带肋钢筋',
            'category_id': categories['material_category_steel'].id,
            'company_id': self.env.company.id,
            'spec_model': 'HRB400E Φ16 采购吨',
            'uom_id': kilogram.id,
            'uom_po_id': ton.id,
        })
        self.assertEqual(rebar_kg.product_id.uom_id, kilogram)
        self.assertEqual(rebar_kg.product_id.uom_po_id, ton)

        locked_plan = self.env['project.material.plan'].sudo().create({
            'project_id': material_project.id,
            'state': 'approved',
            'line_ids': [(0, 0, {
                'material_catalog_id': rebar20.id,
                'quantity': 1.0,
            })],
        })
        with self.assertRaises(UserError):
            locked_plan.line_ids.write({'product_id': rebar.product_id.id})

        supplier = self.env['res.partner'].sudo().create({
            'name': 'Material UOM supplier',
            'supplier_rank': 1,
        })
        purchase_order = self.env['purchase.order'].sudo().create({
            'partner_id': supplier.id,
            'project_id': material_project.id,
            'order_line': [(0, 0, {
                'product_id': rebar.product_id.id,
                'name': rebar.product_id.display_name,
                'product_qty': 2.0,
                'product_uom': ton.id,
                'price_unit': 3567.89,
                'date_planned': fields.Datetime.now(),
            })],
        })
        acceptance = self.env['sc.material.acceptance'].sudo().create({
            'project_id': material_project.id,
            'supplier_id': supplier.id,
            'purchase_order_id': purchase_order.id,
            'line_ids': [(0, 0, {
                'purchase_order_line_id': purchase_order.order_line.id,
                'material_catalog_id': rebar.id,
                'received_qty': 2000.0,
                'accepted_qty': 2000.0,
                'product_uom_id': kilogram.id,
                'result': 'accepted',
            })],
        })
        converted_inbound = self.env['sc.material.inbound'].sudo().create({
            'project_id': material_project.id,
            'supplier_id': supplier.id,
            'acceptance_id': acceptance.id,
        })
        converted_inbound.action_load_acceptance_lines()
        converted_line = converted_inbound.line_ids
        self.assertEqual(converted_line.product_id, rebar.product_id)
        self.assertEqual(converted_line.product_uom_id, kilogram)
        self.assertEqual(converted_line.qty, 2000.0)
        self.assertAlmostEqual(converted_line.unit_price, 3.56789, places=5)
        self.assertAlmostEqual(converted_line.amount, 7135.78)

        source_line = self.env['sc.material.inbound.line'].sudo().create({
            'inbound_id': inbound.id,
            'material_catalog_id': rebar.id,
            'qty': 1.0,
            'unit_price': 3567.89,
        })
        load_inbound = self.env['sc.material.inbound'].sudo().create({
            'project_id': material_project.id,
            'supplier_id': supplier.id,
            'line_ids': [(0, 0, {
                'material_catalog_id': rebar.id,
                'product_uom_id': ton.id,
                'qty': 1.0,
                'unit_price': 3567.89,
            })],
        })
        loaded_return = self.env['sc.material.supplier.return'].sudo().create({
            'project_id': material_project.id,
            'source_inbound_id': load_inbound.id,
            'supplier_id': supplier.id,
        })
        loaded_return.action_load_inbound_lines()
        loaded_line = loaded_return.line_ids
        self.assertTrue(loaded_line.price_auto_generated)
        self.assertAlmostEqual(loaded_line.unit_price, 3567.89, places=5)
        loaded_line.write({'unit_price': loaded_line.unit_price})
        loaded_line.invalidate_recordset()
        self.assertTrue(loaded_line.price_auto_generated)
        loaded_line.write({
            'product_uom_id': kilogram.id,
            'qty': 501.0,
            'unit_price': 3567.89,
        })
        loaded_line.invalidate_recordset()
        self.assertTrue(loaded_line.price_auto_generated)
        self.assertAlmostEqual(loaded_line.unit_price, 3.56789, places=5)
        self.assertAlmostEqual(loaded_line.amount, 1787.51)

        first_return = self.env['sc.material.supplier.return'].sudo().create({
            'project_id': material_project.id,
            'source_inbound_id': inbound.id,
            'supplier_id': supplier.id,
            'line_ids': [(0, 0, {
                'source_inbound_line_id': source_line.id,
                'material_catalog_id': rebar.id,
                'product_uom_id': kilogram.id,
                'qty': 501.0,
            })],
        })
        first_return_line = first_return.line_ids
        self.assertAlmostEqual(first_return_line.unit_price, 3.56789, places=5)
        self.assertAlmostEqual(first_return_line.amount, 1787.51)
        self.assertTrue(first_return_line.price_auto_generated)
        first_return.state = 'returned'
        second_return = self.env['sc.material.supplier.return'].sudo().create({
            'project_id': material_project.id,
            'source_inbound_id': inbound.id,
            'supplier_id': supplier.id,
            'line_ids': [(0, 0, {
                'source_inbound_line_id': source_line.id,
                'material_catalog_id': rebar.id,
                'product_uom_id': kilogram.id,
                'qty': 499.0,
                'unit_price': 3.56789,
            })],
        })
        second_return._check_returnable_quantities()
        excessive_return = self.env['sc.material.supplier.return'].sudo().create({
            'project_id': material_project.id,
            'source_inbound_id': inbound.id,
            'supplier_id': supplier.id,
            'line_ids': [(0, 0, {
                'source_inbound_line_id': source_line.id,
                'material_catalog_id': rebar.id,
                'product_uom_id': ton.id,
                'qty': 3.0,
                'unit_price': 3500.0,
            })],
        })
        with self.assertRaises(ValidationError):
            excessive_return._check_returnable_quantities()
        grouped_return = self.env['sc.material.supplier.return'].sudo().create({
            'project_id': material_project.id,
            'source_inbound_id': inbound.id,
            'supplier_id': supplier.id,
            'line_ids': [
                (0, 0, {
                    'source_inbound_line_id': source_line.id,
                    'material_catalog_id': rebar.id,
                    'product_uom_id': kilogram.id,
                    'qty': 1200.0,
                    'unit_price': 3.56789,
                }),
                (0, 0, {
                    'source_inbound_line_id': source_line.id,
                    'material_catalog_id': rebar.id,
                    'product_uom_id': kilogram.id,
                    'qty': 900.0,
                    'unit_price': 3.56789,
                }),
            ],
        })
        with self.assertRaises(ValidationError):
            grouped_return._check_returnable_quantities()

        negotiated_return = self.env['sc.material.supplier.return'].sudo().create({
            'project_id': material_project.id,
            'source_inbound_id': inbound.id,
            'supplier_id': supplier.id,
            'line_ids': [(0, 0, {
                'source_inbound_line_id': source_line.id,
                'material_catalog_id': rebar.id,
                'product_uom_id': kilogram.id,
                'qty': 1.0,
                'unit_price': 4.0,
            })],
        })
        negotiated_line = negotiated_return.line_ids
        self.assertFalse(negotiated_line.price_auto_generated)
        negotiated_line.write({
            'product_uom_id': ton.id,
        })
        self.assertAlmostEqual(negotiated_line.unit_price, 4000.0)
        self.assertFalse(negotiated_line.price_auto_generated)

        batch_source_line = self.env['sc.material.inbound.line'].sudo().create({
            'inbound_id': inbound.id,
            'material_catalog_id': rebar.id,
            'product_uom_id': kilogram.id,
            'qty': 1000.0,
            'unit_price': 3.56789,
        })
        batch_return_a = self.env['sc.material.supplier.return'].sudo().create({
            'project_id': material_project.id,
            'source_inbound_id': inbound.id,
            'supplier_id': supplier.id,
            'line_ids': [(0, 0, {
                'source_inbound_line_id': batch_source_line.id,
                'material_catalog_id': rebar.id,
                'product_uom_id': kilogram.id,
                'qty': 600.0,
            })],
        })
        batch_return_b = self.env['sc.material.supplier.return'].sudo().create({
            'project_id': material_project.id,
            'source_inbound_id': inbound.id,
            'supplier_id': supplier.id,
            'line_ids': [(0, 0, {
                'source_inbound_line_id': batch_source_line.id,
                'material_catalog_id': rebar.id,
                'product_uom_id': kilogram.id,
                'qty': 600.0,
            })],
        })
        with self.assertRaises(ValidationError):
            (batch_return_a | batch_return_b)._check_returnable_quantities()

        business_company = self.env[
            'sc.tenant.company.registration'
        ]._create_non_customer_space(
            tenant_key='material-uom-business-user',
            purpose='test',
            company_name='Material UOM business company',
        ).company_id
        business_user = self.env['res.users'].sudo().create({
            'name': 'Material UOM business user',
            'login': 'material_uom_business_user',
            'email': 'material_uom_business_user@example.invalid',
            'company_id': business_company.id,
            'company_ids': [(6, 0, [business_company.id])],
            'groups_id': [(6, 0, [
                self.env.ref('base.group_user').id,
                self.env.ref('project.group_project_user').id,
                self.env.ref(
                    'smart_core.group_smart_core_non_customer_data_user'
                ).id,
                self.env.ref(
                    'smart_construction_core.group_sc_cap_material_user'
                ).id,
            ])],
        })
        business_material = MaterialCatalog.with_user(business_user).create({
            'code': 'TEST-MAT-BUSINESS-CREATE',
            'name': '企业材料首次登记',
            'company_id': business_company.id,
            'spec_model': 'BUSINESS-SPEC',
            'uom_id': kilogram.id,
        })
        self.assertTrue(business_material.product_id)
        self.assertEqual(
            MaterialCatalog.with_user(business_user).browse(
                business_material.id
            ).product_id,
            business_material.product_id,
        )
        self.assertEqual(business_material.product_id.uom_id, kilogram)
        self.assertEqual(business_material.product_id.uom_po_id, kilogram)
        forbidden_target = MaterialCatalog.sudo().create({
            'code': 'TEST-MAT-BUSINESS-TARGET',
            'name': '禁止绑定目标产品',
            'company_id': business_company.id,
            'uom_id': kilogram.id,
        })
        with self.assertRaises(UserError):
            MaterialCatalog.with_user(business_user).create({
                'code': 'TEST-MAT-BUSINESS-FORBIDDEN-BIND',
                'name': '禁止绑定既有产品',
                'company_id': business_company.id,
                'uom_id': kilogram.id,
                'product_id': forbidden_target.product_id.id,
            })
        with self.assertRaises(UserError):
            business_material.with_user(business_user).write({
                'product_id': False,
            })
        product_snapshot = business_material.product_id.read([
            'name',
            'default_code',
            'categ_id',
            'company_id',
            'uom_id',
            'uom_po_id',
            'type',
            'purchase_ok',
            'sale_ok',
            'active',
        ])[0]
        business_project = self.env['project.project'].sudo().create({
            'name': 'Material UOM business project',
            'company_id': business_company.id,
        })
        business_plan = self.env['project.material.plan'].with_user(
            business_user
        ).create({
            'project_id': business_project.id,
            'line_ids': [(0, 0, {
                'material_catalog_id': business_material.id,
                'quantity': 1.0,
            })],
        })
        self.assertEqual(
            business_plan.line_ids.product_id,
            business_material.product_id,
        )
        self.assertEqual(
            business_material.product_id.read(list(product_snapshot))[0],
            product_snapshot,
        )
        with self.assertRaises(UserError):
            business_material.with_user(business_user).write({
                'product_id': forbidden_target.product_id.id,
            })

        Scenario = self.env['sc.product.scenario'].sudo().with_context(active_test=False)
        records = Scenario.search([])
        self.assertTrue(records, 'installation produced no scenario facts')
        surface = load_maintained_runtime_surface(self.env)
        projected = {row['key']: row for row in surface['scenarios']}
        self.assertEqual(set(projected), {record.code for record in records if record.entry_ids})
        for record in records.filtered(lambda rec: rec.entry_ids):
            row = projected[record.code]
            self.assertEqual((row['name'], row['active'], row['sequence'], row.get('owner_center', ''), row.get('enablement_scope', '')),
                             (record.name, record.active, record.sequence, record.owner_center or '', record.enablement_scope or ''))
            expected = sorted((entry.menu_id.id, entry.intent, entry.sequence) for entry in record.entry_ids)
            actual = sorted((entry['menu_id'], entry['intent'], entry['sequence']) for entry in row['bindings'])
            self.assertEqual(actual, expected, record.code)
        menus = self.env['ir.ui.menu'].sudo().with_context(**{'ir.ui.menu.full_list': True}).search([('sc_direct_platform_kind', '!=', False)])
        self.assertTrue(menus, 'installation produced no direct-entry facts')
        self.assertEqual(sorted((menu.id, menu.sc_direct_platform_kind) for menu in menus),
                         sorted((row['menu_id'], row['kind']) for row in surface['direct_platform_pages']))

        initialization_action = self.env.ref(
            'smart_construction_core.action_sc_enterprise_initialization'
        )
        initialization_menu = self.env.ref(
            'smart_construction_core.menu_sc_enterprise_initialization'
        )
        initialization_view = self.env.ref(
            'smart_construction_core.view_sc_enterprise_initialization_form'
        )
        result = UiContractV2Handler(
            self.env,
            su_env=self.env['ir.model'].sudo().env,
        ).handle({
            'op': 'action_open',
            'model': 'res.company',
            'action_id': initialization_action.id,
            'menu_id': initialization_menu.id,
            'scene_key': (
                'entry.smart_construction_core.'
                'menu_sc_enterprise_initialization'
            ),
            'view_type': 'form',
            'render_profile': 'readonly',
            'client_type': 'web_pc',
            'accepted_contract_versions': ['2.7.x'],
            'client_contract_capabilities': list(
                WEB_CLIENT_CONTRACT_CAPABILITIES
            ),
            'delivery_profile': 'full',
            'context': {'company_id': self.env.company.id},
        })
        result = (
            result.to_legacy_dict()
            if hasattr(result, 'to_legacy_dict')
            else result
        )
        self.assertTrue(result.get('ok', True), result.get('error'))
        action_rules = {
            str(row.get('actionId') or ''): row
            for row in result['data']['actionContract']['actionRuleList']
            if str(row.get('intent') or '') == 'execute_button'
        }
        native_actions = [
            button
            for button in initialization_view.sudo()._get_combined_arch().iter(
                'button'
            )
            if button.get('type') == 'action'
        ]
        self.assertTrue(native_actions)
        initialization_target_contract_count = 0
        for button in native_actions:
            action_id = int(button.get('name') or 0)
            self.assertGreater(action_id, 0, button.attrib)
            rule = action_rules.get(f'action.id.{action_id}')
            self.assertIsNotNone(
                rule,
                f'installed native action {action_id} is absent from Contract V2',
            )
            target = (
                rule.get('target')
                if isinstance(rule.get('target'), dict)
                else {}
            )
            entry_target = (
                target.get('entry_target')
                if isinstance(target.get('entry_target'), dict)
                else {}
            )
            self.assertEqual(rule.get('executionScope'), 'navigation', rule)
            self.assertEqual(int(target.get('action_id') or 0), action_id, rule)
            self.assertEqual(entry_target.get('type'), 'scene', rule)
            self.assertTrue(
                str(entry_target.get('scene_key') or '').strip(),
                rule,
            )
            target_scene_key = str(entry_target['scene_key']).strip()
            target_result = UiContractV2Handler(
                self.env,
                su_env=self.env['ir.model'].sudo().env,
            ).handle({
                'params': {
                    'source_type': 'scene_contract',
                    'scene_key': target_scene_key,
                    'client_type': 'web_pc',
                    'accepted_contract_versions': ['2.7.x'],
                    'client_contract_capabilities': list(
                        WEB_CLIENT_CONTRACT_CAPABILITIES
                    ),
                    'context': {'company_id': self.env.company.id},
                },
            })
            target_result = (
                target_result.to_legacy_dict()
                if hasattr(target_result, 'to_legacy_dict')
                else target_result
            )
            self.assertTrue(
                target_result.get('ok', True),
                {
                    'source_action_id': action_id,
                    'target_scene_key': target_scene_key,
                    'error': target_result.get('error'),
                },
            )
            target_contract = target_result['data']
            self.assertEqual(
                target_contract['sceneEnvelope']['identity']['key'],
                target_scene_key,
            )
            self.assertEqual(
                target_contract['sceneEnvelope']['nativeTarget']['actionId'],
                action_id,
            )
            initialization_target_contract_count += 1
        for rule in action_rules.values():
            execution_scope = str(rule.get('executionScope') or '').strip()
            self.assertIn(execution_scope, {'navigation', 'context'}, rule)
            if execution_scope != 'context':
                continue
            button = (
                rule.get('button')
                if isinstance(rule.get('button'), dict)
                else {}
            )
            self.assertEqual(button.get('type'), 'server_action', rule)
            self.assertGreater(
                int(button.get('server_action_id') or 0),
                0,
                rule,
            )

        wbs_commands = self._assert_installed_wbs_command_facts()

        record = self.env['sc.product.policy'].sudo().search([('product_key', '=', 'construction.standard')])
        self.assertEqual(len(record), 1)
        policy = record.to_runtime_dict()
        from ..services.locked_menu_policy_contract import (
            load_locked_menu_policy_contract,
        )

        generated = load_locked_menu_policy_contract()["products"][
            "construction.standard"
        ]
        generated_rows = {
            menu["menu_xmlid"]: {
                "scene_key": menu.get("scene_key"),
                "action_xmlid": menu.get("action_xmlid"),
                "res_model": menu.get("res_model"),
                "release_state": menu.get("release_state"),
            }
            for group in generated.get("menu_groups") or []
            for menu in group.get("menus") or []
        }
        product_menus = [
            menu
            for group in policy["menu_groups"]
            for menu in group.get("menus") or []
        ]
        self.assertEqual(
            len({
                str(menu.get("scene_key") or "").strip()
                for menu in product_menus
            }),
            len(product_menus),
        )
        self.assertTrue(all(str(menu.get("scene_key") or "").strip() for menu in product_menus))
        actual_rows = {
            menu["menu_xmlid"]: {
                "scene_key": menu.get("scene_key"),
                "action_xmlid": menu.get("action_xmlid"),
                "res_model": menu.get("res_model"),
                "release_state": menu.get("release_state"),
            }
            for menu in product_menus
        }
        self.assertEqual(actual_rows, generated_rows)
        self.assertEqual(
            record.role_catalog,
            load_locked_menu_policy_contract()["payload"]["role_catalog"],
        )
        admission = self.env["sc.product.scenario"].validate_handling_admission()
        self.assertEqual(admission["status"], "ok")
        self.assertEqual(admission["product_entry_count"], len(product_menus))
        from ..services.handling_capability_catalog import handling_capability_catalog
        handling_rows = handling_capability_catalog(self.env)
        self.assertTrue(handling_rows)
        self.assertTrue(all(row["industry_capabilities"] for row in handling_rows))
        self.assertTrue(all(row["entry_scene_keys"] for row in handling_rows))

        # Upgrade reconciliation: maintained scenario composition is XML-owned
        # and must converge an existing database, including removal of stale
        # entries left by an older product surface.
        seed_path = Path(__file__).resolve().parents[1] / 'data' / 'product_scenario_seed.xml'
        seed_root = ElementTree.parse(seed_path).getroot()
        surface = None
        for function in seed_root.iter('function'):
            if function.get('model') == 'sc.product.scenario' and function.get('name') == 'import_scenario_product_surface':
                value = function.find('value')
                self.assertIsNotNone(value)
                surface = ast.literal_eval(value.get('eval'))
                break
        self.assertIsNotNone(surface)
        accounting_surface = next(
            row for row in surface['scenarios'] if row['key'] == 'accounting.foundation'
        )
        accounting_scenario = self.env['sc.product.scenario'].sudo().search([
            ('code', '=', 'accounting.foundation'),
        ], limit=1)
        self.assertTrue(accounting_scenario)
        declared_menus = {
            self.env.ref(binding['menu_key']).id
            for binding in accounting_surface['bindings']
        }
        stale_menu = self.env.ref(
            'smart_construction_core.menu_sc_project_project'
        )
        self.env['sc.product.scenario.entry'].sudo().create({
            'scenario_id': accounting_scenario.id,
            'menu_id': stale_menu.id,
            'intent': 'view',
            'sequence': 99,
        })
        reconciled = accounting_scenario.import_scenario_product_surface(surface)
        self.assertGreaterEqual(reconciled['removed_entries'], 1)
        self.assertEqual(
            set(accounting_scenario.entry_ids.mapped('menu_id').ids),
            declared_menus,
        )
        self.assertEqual(policy['role_catalog'], record.role_catalog)
        self.assertEqual(policy['role_surface'], record.role_surface)
        def menu_facts(groups):
            return sorted((
                group.get('center_key'), group.get('group_label'), group.get('sequence'),
                group.get('navigation_placement'), group.get('native_menu_xmlid'),
                sorted((menu.get('menu_xmlid'), menu.get('release_state'), menu.get('enabled'))
                       for menu in group.get('menus', [])),
            ) for group in groups)
        self.assertEqual(menu_facts(policy['menu_groups']), menu_facts(record.menu_groups))
        snapshot = self.env['sc.edition.release.snapshot'].sudo().search([
            ('product_key', '=', 'construction.standard'), ('state', '=', 'released'),
            ('is_active', '=', True), ('active', '=', True)], limit=1)
        if snapshot:
            published = load_published_runtime_surface(self.env)
            self.assertEqual(published['scenarios'], snapshot.snapshot_json['policy']['business_scene_composition']['scenarios'])
        catalog = policy['role_catalog']
        roles = sorted(catalog['default_roles'], key=lambda row: (row.get('precedence') or 0, row['role_code']))
        actual_catalog = load_role_catalog_contract(self.env)
        self.assertEqual(actual_catalog['status'], 'ok')
        self.assertEqual(actual_catalog['role_groups_explicit'], {row['role_code']: tuple(row['group_xmlids']) for row in roles})
        self.assertEqual(actual_catalog['role_precedence'], tuple(row['role_code'] for row in roles if row['role_code'] not in catalog.get('capability_role_codes', [])))
        expected_landings = {key: row['landing_scene_candidates'] for key, row in policy['role_surface']['roles'].items()}
        self.assertEqual(load_role_surface_contract(self.env)['roles'], expected_landings)
        self._assert_installed_collection_favorite_contract()
        self._assert_installed_relation_origin_contract()
        # Keep temporary publication facts out of the following independent checks.
        with self.env.cr.savepoint() as board_fixture:
            self._assert_installed_project_board_card_entry()
            board_fixture.rollback()
        with self.env.cr.savepoint() as report_fixture:
            self._assert_installed_labor_report_source_navigation()
            report_fixture.rollback()
        with self.env.cr.savepoint() as administration_fixture:
            self._assert_installed_office_asset_lifecycle()
            administration_fixture.rollback()
        with self.env.cr.savepoint() as intake_fixture:
            self._assert_installed_project_intake_scene()
            intake_fixture.rollback()
        self._assert_installed_quality_and_labor_actions()
        self._assert_installed_tax_quick_create_contract()
        self._assert_attachment_upload_parent_receipt()
        self._assert_authorized_related_field_projections()
        self._assert_payment_funding_advisory_projection()
        self._assert_form_onchange_authorization()
        account_chart_cascade = self._assert_account_chart_acceptance_identity()
        business_company = self.env["sc.tenant.company.registration"]._create_non_customer_space(
            tenant_key="business-workflow-feedback", purpose="test", company_name="Business workflow test",
        ).company_id
        with self.env.cr.savepoint() as lifecycle_fixture:
            self._assert_installed_project_workflow_transitions(business_company)
            lifecycle_fixture.rollback()
        self._assert_project_manager_payment_form_authority(business_company)
        self._assert_supplier_uses_native_payable_default(business_company)
        self._assert_practice_configuration_contracts()
        self._assert_role_authority_and_user_import_boundaries()
        payment_method_projection = self._assert_payment_execution_without_method_does_not_block_submit()
        print('CONFIG_FACT_ALIGNMENT=' + json.dumps({
            'database': self.env.cr.dbname, 'scenarios': len(projected),
            'scenario_entries': sum(len(row['bindings']) for row in projected.values()),
            'direct_menus': len(menus), 'roles': len(roles),
            'centers': len(record.menu_groups), 'published_snapshot_checked': bool(snapshot),
            'initialization_target_contracts': initialization_target_contract_count,
            'wbs_commands': wbs_commands,
            'contract_tax_quick_create': 'matched',
            'attachment_upload_parent_receipt': 'matched',
            'attachment_delete_parent_receipt': 'matched',
            'attachment_timeline_paging': 'matched',
            'zero_decimal_monetary_descriptor': 'matched',
            'authorized_related_field_projections': 'matched',
            'payment_funding_advisory_projection': 'matched',
            'form_onchange_authorization': 'matched',
            'practice_configuration_contracts': 'matched',
            'standard_approval_defaults': 'matched',
            'account_chart_acceptance_identity': 'matched',
            'account_chart_cascade': account_chart_cascade,
            'project_manager_payment_form_authority': 'matched',
            'supplier_native_payable_default': 'matched',
            'payment_execution_without_method': payment_method_projection,
            'relation_search_controls': 'matched',
            'relation_delivery_boundaries': 'matched',
            'mobile_row_entry_delivery': 'matched',
            'project_board_card_entry': 'matched',
            'result': 'matched', 'obligations': ['database_installation', 'installed_facts_to_generated_contract'],
        }, sort_keys=True))

    def _assert_standard_approval_initialization_facts(self):
        source = (
            Path(__file__).resolve().parents[1]
            / 'data'
            / 'approval_policy_seed.xml'
        )
        root = ElementTree.parse(source).getroot()

        def field(node, name):
            child = node.find("field[@name='%s']" % name)
            return (child.text or '').strip() if child is not None else ''

        policy_nodes = [
            node for node in root.findall('.//record')
            if node.get('model') == 'sc.approval.policy'
        ]
        step_nodes = [
            node for node in root.findall('.//record')
            if node.get('model') == 'sc.approval.step'
        ]
        self.assertEqual(len(policy_nodes), 15)
        self.assertEqual(len(step_nodes), 15)

        Policy = self.env['sc.approval.policy'].sudo()
        policies = Policy.browse()
        for node in policy_nodes:
            policy = self.env.ref(
                'smart_construction_core.%s' % node.get('id')
            ).sudo()
            policies |= policy
            self.assertEqual(Policy.search_count([('code', '=', field(node, 'code'))]), 1)
            self.assertTrue(policy.active)
            self.assertFalse(policy.approval_required)
            self.assertEqual(policy.mode, 'none')
            self.assertEqual(len(policy.step_ids), 1)
            self.assertNotIn(
                'user_visible_approval_template',
                policy.note or '',
            )
        self.assertEqual(len(policies), len(policy_nodes))

        expected_step_xmlids = {
            'smart_construction_core.%s' % node.get('id')
            for node in step_nodes
        }
        steps = policies.mapped('step_ids')
        self.assertEqual(len(steps), len(step_nodes))
        self.assertEqual(
            set(steps.get_external_id().values()),
            expected_step_xmlids,
        )

        target_models = sorted(set(policies.mapped('target_model')))
        for target_model in target_models:
            self.assertFalse(
                Policy.is_approval_required(
                    target_model,
                    company=self.env.company,
                ),
                target_model,
            )
        definitions = self.env['tier.definition'].sudo().with_context(
            active_test=False
        ).search([('model', 'in', target_models)])
        linked_definitions = steps.mapped('tier_definition_id')
        self.assertEqual(len(definitions), len(steps))
        self.assertFalse(set(definitions.ids) - set(linked_definitions.ids))
        self.assertFalse(set(linked_definitions.ids) - set(definitions.ids))
        self.assertEqual(len(linked_definitions), len(steps))
        self.assertFalse(definitions.filtered('active'))
        self.assertEqual(
            self.env['tier.review'].sudo().search_count([]),
            0,
        )

        scope_source = (
            Path(__file__).resolve().parents[1]
            / 'data'
            / 'approval_scope_seed.xml'
        )
        scope_root = ElementTree.parse(scope_source).getroot()
        scope_nodes = [
            node for node in scope_root.findall('.//record')
            if node.get('model') == 'sc.approval.scope'
        ]
        self.assertEqual(len(scope_nodes), 17)
        for node in scope_nodes:
            scope = self.env.ref(
                'smart_construction_core.%s' % node.get('id')
            ).sudo()
            self.assertEqual(scope.name, field(node, 'name'))

        approval_class = type(Policy)
        self.assertFalse(hasattr(approval_class, 'USER_VISIBLE_APPROVAL_TEMPLATES'))
        self.assertFalse(hasattr(approval_class, 'USER_VISIBLE_TEMPLATE_MARKER'))
        self.assertFalse(
            hasattr(approval_class, 'apply_user_visible_approval_templates')
        )

        payment_policy = policies.filtered(
            lambda policy: policy.code == 'payment_request_approval'
        )
        self.assertEqual(len(payment_policy), 1)
        with self.env.cr.savepoint() as maintenance_fixture:
            from odoo.tools.safe_eval import safe_eval

            maintained_step = payment_policy.step_ids
            maintained_definition_id = maintained_step.tier_definition_id.id
            self.assertFalse(maintained_step.tier_definition_id.active)

            payment_policy.write({
                'approval_required': True,
                'mode': 'single',
            })
            self.assertEqual(
                maintained_step.tier_definition_id.id,
                maintained_definition_id,
            )
            self.assertTrue(maintained_step.tier_definition_id.active)
            self.assertFalse(maintained_step.tier_definition_id.approve_sequence)

            payment_policy.write({'mode': 'linear'})
            maintained_step.write({
                'name': '企业财务复核',
                'sequence': 25,
                'amount_min': 1000.0,
            })
            before_sync = maintained_step.read([
                'id',
                'name',
                'sequence',
                'approve_group_id',
                'amount_min',
                'tier_definition_id',
            ])
            payment_policy.sync_tier_definitions()
            payment_policy.sync_tier_definitions()
            self.assertEqual(
                maintained_step.read([
                    'id',
                    'name',
                    'sequence',
                    'approve_group_id',
                    'amount_min',
                    'tier_definition_id',
                ]),
                before_sync,
            )
            self.assertEqual(
                maintained_step.tier_definition_id.id,
                maintained_definition_id,
            )
            self.assertTrue(maintained_step.tier_definition_id.active)
            self.assertTrue(
                maintained_step.tier_definition_id.approve_sequence
            )
            self.assertEqual(
                safe_eval(
                    maintained_step.tier_definition_id.definition_domain
                ),
                [('amount', '>=', 1000.0)],
            )

            payment_policy.write({'approval_required': False})
            self.assertEqual(payment_policy.mode, 'none')
            self.assertFalse(maintained_step.tier_definition_id.active)

            payment_policy.write({
                'approval_required': True,
                'mode': 'linear',
            })
            self.assertEqual(
                maintained_step.tier_definition_id.id,
                maintained_definition_id,
            )
            self.assertTrue(maintained_step.tier_definition_id.active)
            self.assertTrue(
                maintained_step.tier_definition_id.approve_sequence
            )
            self.assertEqual(
                safe_eval(
                    maintained_step.tier_definition_id.definition_domain
                ),
                [('amount', '>=', 1000.0)],
            )
            self.assertEqual(
                maintained_step.read([
                    'id',
                    'name',
                    'sequence',
                    'approve_group_id',
                    'amount_min',
                    'tier_definition_id',
                ]),
                before_sync,
            )

            payment_policy.write({'approval_required': False})
            maintained_step.with_context(skip_delete_guard=True).unlink()
            payment_policy.sync_tier_definitions()
            self.assertFalse(payment_policy.step_ids)
            maintenance_fixture.rollback()
        payment_policy.invalidate_recordset()
        self.assertEqual(len(payment_policy.step_ids), 1)

    def _assert_approval_reviewer_guard(self):
        Policy = self.env['sc.approval.policy'].sudo()
        scope_group = self.env.ref(
            'smart_construction_core.group_sc_cap_executive_approver'
        ).sudo()
        original_group_users = set(scope_group.users.ids)
        probe_code = 'init_data_04c_reviewer_guard_probe'
        with self.env.cr.savepoint() as guard_fixture:
            scope_group.write({'users': [(6, 0, [])]})
            Policy.create({
                'name': '审批人有效性检查',
                'code': probe_code,
                'target_model': 'project.project',
                'company_id': self.env.company.id,
                'approval_required': True,
                'mode': 'single',
                'step_ids': [(0, 0, {
                    'name': '有效审批人检查',
                    'approval_scope_key': 'executive',
                })],
            })

            empty_reviewer_project = self.env['project.project'].sudo().create({
                'name': '无有效审批人项目',
                'company_id': self.env.company.id,
            })
            with self.assertRaisesRegex(UserError, '没有启用状态的审批人'):
                empty_reviewer_project.request_validation()
            self.assertFalse(empty_reviewer_project.review_ids)

            admin = self.env.ref('base.user_admin').sudo()
            scope_group.write({'users': [(4, admin.id)]})
            active_reviewer_project = self.env['project.project'].sudo().create({
                'name': '有有效审批人项目',
                'company_id': self.env.company.id,
            })
            reviews = active_reviewer_project.request_validation()
            self.assertTrue(reviews)
            self.assertTrue(all(
                review.reviewer_ids.filtered('active')
                for review in reviews
            ))
            guard_fixture.rollback()

        self.assertFalse(Policy.search([('code', '=', probe_code)]))
        self.assertEqual(
            set(self.env.ref(
                'smart_construction_core.group_sc_cap_executive_approver'
            ).sudo().users.ids),
            original_group_users,
        )

    def _assert_in_flight_approval_definition_stability(self):
        Policy = self.env['sc.approval.policy'].sudo()
        old_scope = self.env.ref(
            'smart_construction_core.group_sc_cap_executive_approver'
        ).sudo()
        new_scope = self.env.ref(
            'smart_construction_core.group_sc_cap_finance_manager'
        ).sudo()
        original_users = {
            old_scope.id: set(old_scope.users.ids),
            new_scope.id: set(new_scope.users.ids),
        }
        probe_code = 'init_data_04c_in_flight_definition_probe'
        with self.env.cr.savepoint() as revision_fixture:
            old_scope.write({'users': [(6, 0, [])]})
            new_scope.write({'users': [(6, 0, [])]})
            admin = self.env.ref('base.user_admin').sudo()
            old_scope.write({'users': [(4, admin.id)]})
            policy = Policy.create({
                'name': '审批中规则修订检查',
                'code': probe_code,
                'target_model': 'project.project',
                'company_id': self.env.company.id,
                'approval_required': True,
                'mode': 'single',
                'step_ids': [(0, 0, {
                    'name': '原审批步骤',
                    'approval_scope_key': 'executive',
                })],
            })
            step = policy.step_ids
            old_definition = step.tier_definition_id
            first_project = self.env['project.project'].sudo().create({
                'name': '审批中修订前项目',
                'company_id': self.env.company.id,
            })
            first_review = first_project.request_validation()
            self.assertEqual(first_review.definition_id, old_definition)
            old_snapshot = old_definition.read([
                'name',
                'reviewer_group_id',
                'definition_domain',
                'approve_sequence',
                'server_action_id',
                'rejected_server_action_id',
            ])[0]

            new_scope.write({'users': [(4, admin.id)]})
            step.write({
                'name': '修订后审批步骤',
                'approval_scope_key': 'finance_manager',
            })
            new_definition = step.tier_definition_id
            self.assertNotEqual(new_definition, old_definition)
            self.assertFalse(old_definition.active)
            self.assertTrue(new_definition.active)
            self.assertEqual(
                old_definition.read([
                    'name',
                    'reviewer_group_id',
                    'definition_domain',
                    'approve_sequence',
                    'server_action_id',
                    'rejected_server_action_id',
                ])[0],
                old_snapshot,
            )
            self.assertEqual(
                first_review.definition_id,
                old_definition,
            )
            self.assertEqual(
                first_review.reviewer_group_id,
                old_scope,
            )
            self.assertIn(admin, first_review.reviewer_ids)
            self.assertEqual(
                new_definition.reviewer_group_id,
                new_scope,
            )

            second_project = self.env['project.project'].sudo().create({
                'name': '审批中修订后项目',
                'company_id': self.env.company.id,
            })
            second_review = second_project.request_validation()
            self.assertEqual(second_review.definition_id, new_definition)
            self.assertEqual(second_review.reviewer_group_id, new_scope)
            self.assertIn(admin, second_review.reviewer_ids)
            revision_fixture.rollback()

        self.assertFalse(Policy.search([('code', '=', probe_code)]))
        self.assertEqual(
            set(self.env.ref(
                'smart_construction_core.group_sc_cap_executive_approver'
            ).sudo().users.ids),
            original_users[old_scope.id],
        )
        self.assertEqual(
            set(self.env.ref(
                'smart_construction_core.group_sc_cap_finance_manager'
            ).sudo().users.ids),
            original_users[new_scope.id],
        )

    def _assert_company_scoped_approval_reviewers(self):
        Company = self.env['res.company'].sudo()
        Users = self.env['res.users'].sudo().with_context(no_reset_password=True)
        Policy = self.env['sc.approval.policy'].sudo()
        review_group = self.env.ref(
            'smart_construction_core.group_sc_cap_executive_approver'
        ).sudo()
        original_group_users = set(review_group.users.ids)
        admin = self.env.ref('base.user_admin').sudo()
        original_admin_company = admin.company_id.id
        original_admin_companies = set(admin.company_ids.ids)
        current_company = self.env.company
        policy_a_code = 'init_data_04c_company_scope_a'
        policy_b_code = 'init_data_04c_company_scope_b'
        other_company_id = False
        other_user_id = False
        with self.env.cr.savepoint() as company_scope_fixture:
            other_company = Company.create({
                'name': '审批人公司隔离测试公司',
            })
            other_company_id = other_company.id
            admin.write({
                'company_id': current_company.id,
                'company_ids': [(6, 0, [current_company.id])],
            })
            review_group.write({'users': [(6, 0, [])]})
            other_user = Users.create({
                'name': '其他公司审批人',
                'login': 'init_data_04c_other_company_reviewer',
                'company_id': other_company.id,
                'company_ids': [(6, 0, [other_company.id])],
                'groups_id': [(6, 0, [
                    self.env.ref('base.group_user').id,
                ])],
            })
            other_user_id = other_user.id
            review_group.write({'users': [(4, other_user.id)]})
            Policy.create({
                'name': '本公司审批人范围',
                'code': policy_a_code,
                'target_model': 'project.project',
                'company_id': current_company.id,
                'approval_required': True,
                'mode': 'single',
                'step_ids': [(0, 0, {
                    'name': '本公司审批步骤',
                    'approval_scope_key': 'executive',
                })],
            })
            Policy.create({
                'name': '其他公司审批人范围',
                'code': policy_b_code,
                'target_model': 'project.project',
                'company_id': other_company.id,
                'approval_required': True,
                'mode': 'single',
                'step_ids': [(0, 0, {
                    'name': '其他公司审批步骤',
                    'approval_scope_key': 'executive',
                })],
            })

            current_project = self.env['project.project'].sudo().create({
                'name': '跨公司审批人过滤前项目',
                'company_id': current_company.id,
            })
            with self.assertRaisesRegex(UserError, '没有启用状态的审批人'):
                current_project.request_validation()
            self.assertFalse(current_project.review_ids)

            review_group.write({'users': [(4, admin.id)]})
            current_project = self.env['project.project'].sudo().create({
                'name': '本公司审批人项目',
                'company_id': current_company.id,
            })
            current_review = current_project.request_validation()
            self.assertEqual(current_review.reviewer_ids, admin)
            self.assertNotIn(other_user, current_review.reviewer_ids)

            other_project = self.env['project.project'].sudo().create({
                'name': '其他公司审批人项目',
                'company_id': other_company.id,
            })
            other_review = other_project.with_company(
                other_company
            ).request_validation()
            self.assertEqual(other_review.reviewer_ids, other_user)
            self.assertNotIn(admin, other_review.reviewer_ids)
            company_scope_fixture.rollback()

        self.assertFalse(Policy.search([('code', 'in', [
            policy_a_code,
            policy_b_code,
        ])]))
        self.assertEqual(
            set(self.env.ref(
                'smart_construction_core.group_sc_cap_executive_approver'
            ).sudo().users.ids),
            original_group_users,
        )
        self.assertEqual(
            self.env.ref('base.user_admin').sudo().company_id.id,
            original_admin_company,
        )
        self.assertEqual(
            set(self.env.ref('base.user_admin').sudo().company_ids.ids),
            original_admin_companies,
        )
        self.assertFalse(Company.search_count([('id', '=', other_company_id)]))
        self.assertFalse(Users.search_count([('id', '=', other_user_id)]))

    def _assert_self_approval_is_blocked(self):
        Users = self.env['res.users'].sudo().with_context(no_reset_password=True)
        Policy = self.env['sc.approval.policy'].sudo()
        review_group = self.env.ref(
            'smart_construction_core.group_sc_cap_executive_approver'
        ).sudo()
        original_group_users = set(review_group.users.ids)
        base_group = self.env.ref('base.group_user')
        project_group = self.env.ref('project.group_project_user')
        company = self.env.company
        policy_code = 'init_data_04c_self_approval_probe'
        requester_id = False
        reviewer_id = False
        with self.env.cr.savepoint() as self_approval_fixture:
            review_group.write({'users': [(6, 0, [])]})
            requester = Users.create({
                'name': '自审申请人',
                'login': 'init_data_04c_self_approval_requester',
                'company_id': company.id,
                'company_ids': [(6, 0, [company.id])],
                'groups_id': [(6, 0, [
                    base_group.id,
                    project_group.id,
                    review_group.id,
                ])],
            })
            requester_id = requester.id
            reviewer = Users.create({
                'name': '独立审批人',
                'login': 'init_data_04c_independent_reviewer',
                'company_id': company.id,
                'company_ids': [(6, 0, [company.id])],
                'groups_id': [(6, 0, [
                    base_group.id,
                    project_group.id,
                ])],
            })
            reviewer_id = reviewer.id
            Policy.create({
                'name': '禁止自审检查',
                'code': policy_code,
                'target_model': 'project.project',
                'company_id': company.id,
                'approval_required': True,
                'mode': 'single',
                'step_ids': [(0, 0, {
                    'name': '独立审批步骤',
                    'approval_scope_key': 'executive',
                })],
            })

            self_only_project = self.env['project.project'].sudo().create({
                'name': '仅有申请人的审批项目',
                'company_id': company.id,
            })
            with self.assertRaisesRegex(UserError, '没有独立于申请人的审批人'):
                self_only_project.with_user(requester).request_validation()
            self.assertFalse(self_only_project.review_ids)

            review_group.write({'users': [(4, reviewer.id)]})
            reviewed_project = self.env['project.project'].sudo().create({
                'name': '申请人不得自审项目',
                'company_id': company.id,
            })
            review = reviewed_project.with_user(
                requester
            ).request_validation()
            self.assertEqual(review.requested_by, requester)
            self.assertEqual(review.reviewer_ids, reviewer)
            self.assertNotIn(requester, review.reviewer_ids)
            self.assertTrue(reviewed_project.with_user(reviewer).can_review)
            with self.assertRaisesRegex(AccessError, '申请人不能审批或驳回'):
                reviewed_project.with_user(requester).validate_tier()
            with self.assertRaisesRegex(AccessError, '申请人不能审批或驳回'):
                reviewed_project.with_user(requester).reject_tier()
            self_approval_fixture.rollback()

        self.assertFalse(Policy.search([('code', '=', policy_code)]))
        self.assertFalse(Users.search_count([('id', 'in', [
            requester_id,
            reviewer_id,
        ])]))
        self.assertEqual(
            set(self.env.ref(
                'smart_construction_core.group_sc_cap_executive_approver'
            ).sudo().users.ids),
            original_group_users,
        )

    def _assert_project_owner_approval_binding(self):
        Users = self.env['res.users'].sudo().with_context(no_reset_password=True)
        Policy = self.env['sc.approval.policy'].sudo()
        review_group = self.env.ref(
            'smart_construction_core.group_sc_cap_project_manager'
        ).sudo()
        original_group_users = set(review_group.users.ids)
        base_group = self.env.ref('base.group_user')
        project_group = self.env.ref('project.group_project_user')
        company = self.env.company
        policy_code = 'init_data_04c_project_owner_probe'
        owner_id = False
        peer_id = False
        with self.env.cr.savepoint() as project_owner_fixture:
            review_group.write({'users': [(6, 0, [])]})
            owner = Users.create({
                'name': '当前项目负责人',
                'login': 'init_data_04c_current_project_owner',
                'company_id': company.id,
                'company_ids': [(6, 0, [company.id])],
                'groups_id': [(6, 0, [
                    base_group.id,
                    project_group.id,
                    review_group.id,
                ])],
            })
            owner_id = owner.id
            peer = Users.create({
                'name': '其他项目经理',
                'login': 'init_data_04c_other_project_manager',
                'company_id': company.id,
                'company_ids': [(6, 0, [company.id])],
                'groups_id': [(6, 0, [
                    base_group.id,
                    project_group.id,
                    review_group.id,
                ])],
            })
            peer_id = peer.id
            Policy.create({
                'name': '当前项目负责人审批',
                'code': policy_code,
                'target_model': 'project.project',
                'company_id': company.id,
                'approval_required': True,
                'mode': 'single',
                'step_ids': [(0, 0, {
                    'name': '项目负责人审批步骤',
                    'approval_scope_key': 'project_manager',
                })],
            })

            owned_project = self.env['project.project'].sudo().create({
                'name': '绑定当前负责人项目',
                'company_id': company.id,
                'user_id': owner.id,
            })
            owned_review = owned_project.request_validation()
            self.assertEqual(owned_review.reviewer_ids, owner)
            self.assertNotIn(peer, owned_review.reviewer_ids)

            unowned_project = self.env['project.project'].sudo().create({
                'name': '无负责人项目',
                'company_id': company.id,
                'user_id': False,
            })
            with self.assertRaisesRegex(UserError, '当前项目负责人不在有效审批资格'):
                unowned_project.request_validation()
            self.assertFalse(unowned_project.review_ids)

            review_group.write({'users': [(3, owner.id)]})
            disqualified_project = self.env['project.project'].sudo().create({
                'name': '负责人无审批资格项目',
                'company_id': company.id,
                'user_id': owner.id,
            })
            with self.assertRaisesRegex(UserError, '当前项目负责人不在有效审批资格'):
                disqualified_project.request_validation()
            self.assertFalse(disqualified_project.review_ids)
            project_owner_fixture.rollback()

        self.assertFalse(Policy.search([('code', '=', policy_code)]))
        self.assertFalse(Users.search_count([('id', 'in', [owner_id, peer_id])]))
        self.assertEqual(
            set(self.env.ref(
                'smart_construction_core.group_sc_cap_project_manager'
            ).sudo().users.ids),
            original_group_users,
        )

    def _assert_enterprise_initialization_domains(self):
        from ..services.enterprise_initialization_diagnosis import (
            CONTRACT_VERSION,
            enterprise_initialization_catalog,
            evaluate_enterprise_initialization_domain,
        )
        from ..core_extension_system_init_rows import (
            build_enterprise_enablement_contract,
        )
        from ..handlers.enterprise_initialization import (
            EnterpriseInitializationCatalogGetHandler,
            EnterpriseInitializationDomainGetHandler,
        )
        from odoo.addons.smart_core.core.navigation_entry_target import (
            build_web_surface_entry_target,
            target_route,
        )

        company = self.env.company
        actor_env = self.env(
            user=SUPERUSER_ID,
            context={**self.env.context, "company_id": company.id},
        )
        catalog = enterprise_initialization_catalog(actor_env, company)
        self.assertEqual(catalog["contract_version"], CONTRACT_VERSION)
        self.assertEqual(catalog["company"]["id"], company.id)
        self.assertEqual(
            [row["domain_id"] for row in catalog["domains"]],
            [
                "D-01", "D-02", "D-03", "D-04", "D-05", "D-06",
                "D-07", "D-08", "D-09", "D-10", "D-11", "D-12",
            ],
        )
        self.assertTrue(all(
            row["read_intent"]
            == "enterprise.initialization.domain.get"
            for row in catalog["domains"]
        ))
        self.assertFalse(any("status" in row for row in catalog["domains"]))

        for domain_id in (
            "D-01", "D-02", "D-03", "D-04", "D-05", "D-06",
            "D-07", "D-08", "D-09", "D-10", "D-11", "D-12",
        ):
            result = evaluate_enterprise_initialization_domain(
                actor_env,
                domain_id,
                company,
                allowed=True,
            )
            self.assertEqual(result["contract_version"], CONTRACT_VERSION)
            self.assertEqual(result["domain"]["domain_id"], domain_id)
            self.assertTrue(result["facts"])
            for fact in result["facts"]:
                self.assertTrue(
                    fact["observed_label"],
                    (domain_id, fact["fact_id"]),
                )
                if fact["state"] == "satisfied":
                    self.assertNotIn(
                        "尚未",
                        fact["requirement"],
                        (domain_id, fact["fact_id"], fact["state"]),
                    )
                if fact["state"] == "runtime_dependent":
                    self.assertTrue(
                        any(
                            token in fact["requirement"]
                            for token in (
                                "办理",
                                "动态",
                                "具体",
                                "保留",
                            )
                        ),
                        (domain_id, fact["fact_id"], fact["requirement"]),
                    )
                if isinstance(fact["observed"], dict):
                    for raw_key in fact["observed"]:
                        self.assertNotIn(
                            str(raw_key),
                            fact["observed_label"],
                            (domain_id, fact["fact_id"]),
                        )
            issue_fact_ids = {
                issue["fact_id"]
                for issue in result["issues"]
            }
            for fact in result["facts"]:
                self.assertEqual(
                    fact["fact_id"] in issue_fact_ids,
                    fact["state"] in {"missing", "invalid"},
                    (domain_id, fact["fact_id"], fact["state"]),
                )
            for issue in result["issues"]:
                self.assertTrue(issue["title"])
                self.assertTrue(issue["message"])
                fact = next(
                    row for row in result["facts"]
                    if row["fact_id"] == issue["fact_id"]
                )
                self.assertTrue(fact["action_key"])
                self.assertLessEqual(
                    {action["key"] for action in issue["actions"]},
                    {action["key"] for action in result["actions"]},
                )
            if domain_id == "D-06":
                execution_fact = next(
                    fact for fact in result["facts"]
                    if fact["fact_id"] == "approval_execution"
                )
                if execution_fact["state"] == "not_applicable":
                    self.assertEqual(
                        execution_fact["requirement"],
                        "当前未启用审批规则，业务按原流程办理。",
                    )
            self.assertIn(result["status"], {
                "ready",
                "not_configured",
                "misconfigured",
                "runtime_dependent",
                "not_applicable",
            })
            payload = json.dumps(result, ensure_ascii=False)
            self.assertNotIn('"user_ids"', payload)
            self.assertNotIn('"reviewer_ids"', payload)
            self.assertNotIn('"in_flight_records"', payload)

        forbidden = evaluate_enterprise_initialization_domain(
            actor_env,
            "D-06",
            company,
            allowed=False,
        )
        self.assertEqual(forbidden["status"], "forbidden")
        self.assertEqual(forbidden["status_label"], "当前用户无权查看")
        self.assertEqual(forbidden["facts"], [])
        self.assertEqual(forbidden["issues"], [])
        self.assertEqual(forbidden["actions"], [])
        self.assertNotIn(str(company.id), json.dumps(forbidden["facts"]))

        action = self.env.ref(
            "smart_construction_core.action_sc_enterprise_initialization"
        )
        menu = self.env.ref(
            "smart_construction_core.menu_sc_enterprise_initialization"
        )
        target = build_web_surface_entry_target(
            action.context,
            menu_id=menu.id,
            action_id=action.id,
            model=action.res_model,
            view_modes=["form"],
        )
        self.assertEqual(target["type"], "admin_surface")
        self.assertEqual(target["surface"], "enterprise_initialization")
        self.assertEqual(target_route(target), "/admin/enterprise-initialization")
        self.assertEqual(
            target["entry_target"] if "entry_target" in target else target["route"],
            target["route"],
        )

        system_init_contract = build_enterprise_enablement_contract(
            actor_env,
            actor_env.user,
        )
        mainline = system_init_contract["mainline"]
        self.assertEqual(mainline["version"], "v2")
        self.assertEqual(mainline["current_company_id"], company.id)
        self.assertEqual(len(mainline["steps"]), 12)
        self.assertTrue(all(
            row["load_mode"] == "on_demand"
            and row["read_intent"] == "enterprise.initialization.domain.get"
            and "status" not in row
            for row in mainline["steps"]
        ))

        with self.env.cr.savepoint() as initialization_fixture:
            try:
                Users = self.env["res.users"].sudo().with_context(
                    no_reset_password=True,
                )
                base_group = self.env.ref("base.group_user")
                user = Users.create({
                    "name": "企业初始化领域事实人员",
                    "login": "init_data_04d_enterprise_domain_user",
                    "email": "init-data-04d-user@example.invalid",
                    "password": "Init-data-04d-test-password",
                    "company_id": company.id,
                    "company_ids": [(6, 0, [company.id])],
                    "groups_id": [(6, 0, [
                        base_group.id,
                    ])],
                    "sc_runtime_user_managed": True,
                })
                user_env = self.env(
                    user=user.id,
                    context={
                        **self.env.context,
                        "allowed_company_ids": [company.id],
                        "company_id": company.id,
                    },
                )
                forbidden_handler = EnterpriseInitializationDomainGetHandler(
                    user_env
                ).handle(params={"domain_id": "D-04"})
                self.assertTrue(forbidden_handler["ok"])
                self.assertEqual(
                    forbidden_handler["data"]["status"],
                    "forbidden",
                )
                self.assertEqual(forbidden_handler["data"]["facts"], [])
                config_group = self.env.ref(
                    "smart_construction_core."
                    "group_sc_cap_business_config_admin"
                ).sudo()
                config_user = Users.create({
                    "name": "企业初始化领域配置管理员",
                    "login": "init_data_04d_enterprise_domain_config_admin",
                    "email": "init-data-04d-admin@example.invalid",
                    "password": "Init-data-04d-admin-password",
                    "company_id": company.id,
                    "company_ids": [(6, 0, [company.id])],
                    "groups_id": [(6, 0, [
                        base_group.id,
                        config_group.id,
                    ])],
                    "sc_runtime_user_managed": True,
                })
                authorized_env = self.env(
                    user=config_user.id,
                    context={
                        **self.env.context,
                        "allowed_company_ids": [company.id],
                        "company_id": company.id,
                    },
                )
                material_manager_group = self.env.ref(
                    "smart_construction_core."
                    "group_sc_cap_material_manager"
                ).sudo()
                accounting_manager_group = self.env.ref(
                    "smart_construction_core."
                    "group_sc_cap_accounting_manager"
                ).sudo()
                setup_user = Users.create({
                    "name": "企业初始化领域能力管理员",
                    "login": (
                        "init_data_05_domain_capability_admin"
                    ),
                    "email": (
                        "init-data-05-domain-admin@example.invalid"
                    ),
                    "password": "Init-data-05-domain-password",
                    "company_id": company.id,
                    "company_ids": [(6, 0, [company.id])],
                    "groups_id": [(6, 0, sorted({
                        base_group.id,
                        config_group.id,
                        material_manager_group.id,
                        accounting_manager_group.id,
                    }))],
                    "sc_runtime_user_managed": True,
                })
                setup_env = self.env(
                    user=setup_user.id,
                    context={
                        **self.env.context,
                        "allowed_company_ids": [company.id],
                        "company_id": company.id,
                    },
                )
                catalog_handler = EnterpriseInitializationCatalogGetHandler(
                    authorized_env
                ).handle(params={})
                self.assertTrue(catalog_handler["ok"])
                self.assertEqual(
                    len(catalog_handler["data"]["domains"]),
                    12,
                )
                domain_handler = EnterpriseInitializationDomainGetHandler(
                    authorized_env
                ).handle(params={"domain_id": "D-01"})
                self.assertTrue(domain_handler["ok"])
                self.assertEqual(
                    domain_handler["data"]["domain"]["domain_id"],
                    "D-01",
                )
                mismatch_handler = EnterpriseInitializationDomainGetHandler(
                    authorized_env
                ).handle(params={
                    "domain_id": "D-01",
                    "company_id": company.id + 999,
                })
                self.assertFalse(mismatch_handler["ok"])
                self.assertEqual(
                    mismatch_handler["error"]["reason_code"],
                    "COMPANY_CONTEXT_MISMATCH",
                )

                def authorized_actions(domain_id, actor_env=None):
                    result = evaluate_enterprise_initialization_domain(
                        actor_env or authorized_env,
                        domain_id,
                        company,
                        allowed=True,
                    )
                    return {
                        row["target"]["action_xmlid"]
                        for row in result["actions"]
                    }

                self.assertIn(
                    "smart_construction_core."
                    "action_sc_product_system_parameter_v1",
                    authorized_actions("D-01"),
                )
                self.assertIn(
                    "smart_construction_core.action_sc_approval_policy",
                    authorized_actions("D-06"),
                )
                diagnosis_model = self.env[
                    "sc.enterprise.initialization.diagnosis"
                ]
                # Installed editions can enable cost by default. Exercise
                # both applicability states without assuming a seed default.
                for scene_keys, expected_actions in (
                    ((), set()),
                    (("cost.budgeting",), {
                        "smart_construction_core.action_project_cost_code",
                        "smart_construction_core.action_sc_product_system_parameter_v1",
                    }),
                ):
                    with self.subTest(cost_scenes=scene_keys), patch.object(
                        type(diagnosis_model),
                        "_company_business_scope",
                        return_value={"scene_keys": scene_keys, "models": ()},
                    ):
                        self.assertEqual(authorized_actions("D-08"), expected_actions)
                with patch.object(
                    type(diagnosis_model),
                    "_company_business_scope",
                    return_value={
                        "scene_keys": (),
                        "models": (),
                    },
                ):
                    self.assertEqual(
                        authorized_actions("D-08"),
                        set(),
                        "actions owned only by not-applicable facts must not be delivered",
                    )
                with patch.object(
                    type(diagnosis_model),
                    "_company_business_scope",
                    return_value={
                        "scene_keys": ("supply.inventory",),
                        "models": (),
                    },
                ):
                    material_actions = authorized_actions(
                        "D-09",
                        setup_env,
                    )
                self.assertLessEqual(
                    {
                        "product.product_category_action_form",
                        "uom.product_uom_form_action",
                        "stock.action_warehouse_form",
                        "stock.action_location_form",
                        "smart_construction_core."
                        "action_sc_material_product_template",
                    },
                    material_actions,
                )
                with patch.object(
                    type(diagnosis_model),
                    "_company_business_scope",
                    return_value={
                        "scene_keys": ("finance.payment_approval",),
                        "models": (),
                    },
                ):
                    finance_result = (
                        evaluate_enterprise_initialization_domain(
                            setup_env,
                            "D-10",
                            company,
                            allowed=True,
                        )
                    )
                finance_facts = {
                    fact["fact_id"]: fact
                    for fact in finance_result["facts"]
                }
                self.assertEqual(
                    finance_facts["journals"]["action_key"],
                    "account.journal",
                )
                self.assertEqual(
                    finance_facts["taxes"]["action_key"],
                    "account.tax",
                )
                self.assertLessEqual(
                    {
                        "smart_construction_core."
                        "action_sc_account_chart_foundation",
                        "smart_construction_core."
                        "action_sc_account_journal_foundation",
                        "smart_construction_core."
                        "action_sc_product_system_parameter_v1",
                    },
                    {
                        action["target"]["action_xmlid"]
                        for action in finance_result["actions"]
                    },
                )
                before_jobs = evaluate_enterprise_initialization_domain(
                    authorized_env,
                    "D-03",
                    company,
                    allowed=True,
                )
                job_issue = next(
                    (
                        issue for issue in before_jobs["issues"]
                        if issue["fact_id"] == "jobs"
                    ),
                    None,
                )
                if job_issue:
                    self.assertIn(
                        "smart_construction_core."
                        "action_sc_product_job_management_v1",
                        {
                            action["target"]["action_xmlid"]
                            for action in job_issue["actions"]
                        },
                    )

                with self.env.cr.savepoint() as parameter_fixture:
                    try:
                        from ..handlers.product_system_parameter_change import (
                            ProductSystemParameterPublishHandler,
                        )
                        publish = ProductSystemParameterPublishHandler(
                            authorized_env
                        )
                        disabled_result = publish.handle(params={
                            "parameter_key": "cost_ledger_source",
                            "proposed_value": "disabled",
                            "change_reason": (
                                "INIT-DATA-05A disable automatic costing"
                            ),
                        })
                        self.assertTrue(
                            disabled_result["ok"],
                            disabled_result,
                        )
                        self.assertFalse(
                            company.sc_cost_from_account_move
                            or company.sc_cost_from_purchase
                            or company.sc_cost_from_stock
                        )
                        identity = evaluate_enterprise_initialization_domain(
                            authorized_env,
                            "D-01",
                            company,
                            allowed=True,
                        )
                        cost_fact = next(
                            fact for fact in identity["facts"]
                            if fact["fact_id"] == "cost_fact_source"
                        )
                        self.assertEqual(cost_fact["state"], "satisfied")
                        self.assertEqual(
                            cost_fact["observed_label"],
                            "暂不自动归集",
                        )
                        self.assertFalse(any(
                            issue["fact_id"] == "cost_fact_source"
                            for issue in identity["issues"]
                        ))

                        payment_result = publish.handle(params={
                            "parameter_key": "default_payment_terms",
                            "proposed_value": "advance",
                            "change_reason": (
                                "INIT-DATA-05A payment parameter readback"
                            ),
                        })
                        self.assertTrue(payment_result["ok"], payment_result)
                        identity_after = (
                            evaluate_enterprise_initialization_domain(
                                authorized_env,
                                "D-01",
                                company,
                                allowed=True,
                            )
                        )
                        payment_fact = next(
                            fact for fact in identity_after["facts"]
                            if fact["fact_id"] == "payment_terms"
                        )
                        self.assertEqual(payment_fact["observed_label"], "预付款")
                        self.assertFalse(any(
                            issue["fact_id"] == "payment_terms"
                            for issue in identity_after["issues"]
                        ))
                    finally:
                        parameter_fixture.rollback()
                        self.env.invalidate_all()

                with self.env.cr.savepoint() as master_data_fixture:
                    try:
                        priority_company = self.env["res.company"].sudo().create({
                            "name": "INIT-DATA-05 空企业",
                            "currency_id": company.currency_id.id,
                            "country_id": (
                                company.country_id.id
                                or self.env.ref("base.cn").id
                            ),
                        })
                        priority_user = Users.create({
                            "name": "INIT-DATA-05 企业配置管理员",
                            "login": (
                                "init_data_05_priority_config_admin"
                            ),
                            "email": (
                                "init-data-05-priority@example.invalid"
                            ),
                            "password": "Init-data-05-priority-password",
                            "company_id": priority_company.id,
                            "company_ids": [(6, 0, [
                                priority_company.id,
                            ])],
                            "groups_id": [(6, 0, sorted({
                                base_group.id,
                                config_group.id,
                                material_manager_group.id,
                                accounting_manager_group.id,
                            }))],
                            "sc_runtime_user_managed": True,
                        })
                        priority_env = self.env(
                            user=priority_user.id,
                            context={
                                **self.env.context,
                                "allowed_company_ids": [
                                    priority_company.id,
                                ],
                                "company_id": priority_company.id,
                            },
                        )
                        diagnosis_model = self.env[
                            "sc.enterprise.initialization.diagnosis"
                        ]
                        material_scope = lambda *args, **kwargs: {
                            "scene_keys": ("supply.inventory",),
                            "models": (),
                        }
                        with patch.object(
                            type(diagnosis_model),
                            "_company_business_scope",
                            new=material_scope,
                        ):
                            existing_warehouses = priority_env[
                                "stock.warehouse"
                            ].search([
                                ("company_id", "=", priority_company.id),
                            ])
                            if existing_warehouses:
                                existing_warehouses.sudo().write({
                                    "active": False,
                                })
                            before_material = (
                                evaluate_enterprise_initialization_domain(
                                    priority_env,
                                    "D-09",
                                    priority_company,
                                    allowed=True,
                                )
                            )
                            before_facts = {
                                fact["fact_id"]: fact
                                for fact in before_material["facts"]
                            }
                            warehouse_issue = next(
                                issue for issue in before_material["issues"]
                                if issue["fact_id"] == "warehouses"
                            )
                            self.assertIn(
                                "stock.action_warehouse_form",
                                {
                                    action["target"]["action_xmlid"]
                                    for action in warehouse_issue["actions"]
                                },
                            )

                            warehouse = priority_env[
                                "stock.warehouse"
                            ].create({
                                "name": "初始化仓库",
                                "code": "INIT05",
                                "company_id": priority_company.id,
                            })
                            self.assertTrue(warehouse.exists())
                            after_material = (
                                evaluate_enterprise_initialization_domain(
                                    priority_env,
                                    "D-09",
                                    priority_company,
                                    allowed=True,
                                )
                            )
                            after_facts = {
                                fact["fact_id"]: fact
                                for fact in after_material["facts"]
                            }
                            self.assertEqual(
                                before_facts["warehouses"]["state"],
                                "missing",
                            )
                            self.assertEqual(
                                after_facts["warehouses"]["state"],
                                "satisfied",
                            )
                            self.assertFalse(any(
                                issue["fact_id"] == "warehouses"
                                for issue in after_material["issues"]
                            ))

                        category = priority_env[
                            "product.category"
                        ].create({
                            "name": "初始化材料分类",
                        })
                        self.assertTrue(category.exists())
                        uom_category = priority_env[
                            "uom.category"
                        ].create({
                            "name": "初始化计量分类",
                        })
                        unit = priority_env["uom.uom"].create({
                            "name": "初始化计量单位",
                            "category_id": uom_category.id,
                            "uom_type": "reference",
                        })
                        self.assertTrue(unit.exists())
                        with patch.object(
                            type(diagnosis_model),
                            "_company_business_scope",
                            new=material_scope,
                        ):
                            material_after_master_data = (
                                evaluate_enterprise_initialization_domain(
                                    priority_env,
                                    "D-09",
                                    priority_company,
                                    allowed=True,
                                )
                            )
                            material_after_facts = {
                                fact["fact_id"]: fact
                                for fact in material_after_master_data["facts"]
                            }
                            self.assertEqual(
                                material_after_facts[
                                    "product_categories"
                                ]["observed"],
                                before_facts[
                                    "product_categories"
                                ]["observed"] + 1,
                            )
                            self.assertEqual(
                                material_after_facts[
                                    "units_of_measure"
                                ]["observed"],
                                before_facts[
                                    "units_of_measure"
                                ]["observed"] + 1,
                            )

                        finance_scope = lambda *args, **kwargs: {
                            "scene_keys": ("finance.payment_approval",),
                            "models": (),
                        }
                        with patch.object(
                            type(diagnosis_model),
                            "_company_business_scope",
                            new=finance_scope,
                        ):
                            before_finance = (
                                evaluate_enterprise_initialization_domain(
                                    priority_env,
                                    "D-10",
                                    priority_company,
                                    allowed=True,
                                )
                            )
                            before_finance_facts = {
                                fact["fact_id"]: fact
                                for fact in before_finance["facts"]
                            }
                            self.assertNotEqual(
                                before_finance_facts["accounts"]["state"],
                                "satisfied",
                            )
                            self.assertNotEqual(
                                before_finance_facts["journals"]["state"],
                                "satisfied",
                            )
                            journal = priority_env[
                                "account.journal"
                            ].create({
                                "name": "初始化日记账",
                                "code": "INI05",
                                "type": "general",
                                "company_id": priority_company.id,
                            })
                            tax_group = priority_env[
                                "account.tax.group"
                            ].create({
                                "name": "初始化税组",
                                "company_id": priority_company.id,
                            })
                            tax = priority_env[
                                "account.tax"
                            ].create({
                                "name": "初始化税配置",
                                "amount": 6.0,
                                "type_tax_use": "sale",
                                "company_id": priority_company.id,
                                "tax_group_id": tax_group.id,
                            })
                            account = priority_env[
                                "account.account"
                            ].create({
                                "name": "初始化会计科目",
                                "code": "INIT05",
                                "account_type": "asset_current",
                                "company_id": priority_company.id,
                            })
                            self.assertTrue(
                                journal.exists()
                                and tax.exists()
                                and account.exists()
                            )
                            after_finance = (
                                evaluate_enterprise_initialization_domain(
                                    priority_env,
                                    "D-10",
                                    priority_company,
                                    allowed=True,
                                )
                            )
                            after_finance_facts = {
                                fact["fact_id"]: fact
                                for fact in after_finance["facts"]
                            }
                            for fact_id in (
                                "accounts",
                                "journals",
                                "taxes",
                            ):
                                self.assertEqual(
                                    before_finance_facts[
                                        fact_id
                                    ]["state"] in {
                                        "missing",
                                        "not_applicable",
                                    },
                                    True,
                                )
                                self.assertEqual(
                                    after_finance_facts[
                                        fact_id
                                    ]["state"],
                                    "satisfied",
                                )
                    finally:
                        master_data_fixture.rollback()
                        self.env.invalidate_all()

                department = self.env["hr.department"].sudo().create({
                    "name": "企业初始化领域部门",
                    "company_id": company.id,
                })
                job = self.env["hr.job"].sudo().create({
                    "name": "企业初始化领域岗位",
                    "company_id": company.id,
                    "department_id": department.id,
                })
                employee = self.env["hr.employee"].sudo().search([
                    ("user_id", "=", user.id),
                    ("company_id", "=", company.id),
                ], limit=1)
                if not employee:
                    employee = self.env["hr.employee"].sudo().create({
                        "name": user.name,
                        "company_id": company.id,
                        "user_id": user.id,
                    })
                self.assertTrue(employee.active)
                personnel_before = evaluate_enterprise_initialization_domain(
                    authorized_env,
                    "D-04",
                    company,
                    allowed=True,
                )
                personnel_facts_before = {
                    fact["fact_id"]: fact["observed"]
                    for fact in personnel_before["facts"]
                }
                employee.write({
                    "department_id": department.id,
                    "job_id": job.id,
                })
                personnel_positioned = (
                    evaluate_enterprise_initialization_domain(
                        authorized_env,
                        "D-04",
                        company,
                        allowed=True,
                    )
                )
                personnel_positioned_facts = {
                    fact["fact_id"]: fact["observed"]
                    for fact in personnel_positioned["facts"]
                }
                self.assertEqual(
                    personnel_positioned_facts[
                        "employee_org_position"
                    ],
                    personnel_facts_before[
                        "employee_org_position"
                    ] + 1,
                )
                portal_group = self.env.ref("base.group_portal")
                shared_user = Users.create({
                    "name": "企业初始化共享账号",
                    "login": "init_data_04d_shared_enterprise_user",
                    "email": "init-data-04d-shared@example.invalid",
                    "password": "Init-data-04d-shared-password",
                    "company_id": company.id,
                    "company_ids": [(6, 0, [company.id])],
                    "groups_id": [(6, 0, [portal_group.id])],
                })
                self.assertTrue(shared_user.share)
                if not shared_user.employee_id:
                    self.env["hr.employee"].sudo().create({
                        "name": shared_user.name,
                        "company_id": company.id,
                        "user_id": shared_user.id,
                    })
                personnel_after = evaluate_enterprise_initialization_domain(
                    authorized_env,
                    "D-04",
                    company,
                    allowed=True,
                )
                personnel_facts_after = {
                    fact["fact_id"]: fact["observed"]
                    for fact in personnel_after["facts"]
                }
                self.assertEqual(
                    personnel_facts_after["internal_users"],
                    personnel_facts_before["internal_users"],
                )
                self.assertEqual(
                    personnel_facts_after["employee_user_link"],
                    personnel_facts_before["employee_user_link"],
                )
                self.assertGreaterEqual(
                    personnel_facts_after["employees"],
                    personnel_facts_before["employees"] + 1,
                )

                blank_company = self.env["res.company"].sudo().create({
                    "name": "INIT-DATA-05 无关联员工公司",
                    "currency_id": company.currency_id.id,
                    "country_id": (
                        company.country_id.id
                        or self.env.ref("base.cn").id
                    ),
                })
                blank_personnel = (
                    evaluate_enterprise_initialization_domain(
                        authorized_env,
                        "D-04",
                        blank_company,
                        allowed=True,
                    )
                )
                blank_personnel_facts = {
                    fact["fact_id"]: fact
                    for fact in blank_personnel["facts"]
                }
                self.assertEqual(
                    blank_personnel_facts[
                        "employee_org_position"
                    ]["state"],
                    "not_applicable",
                )

                Role = self.env["sc.business.role"].sudo()
                role = Role.with_company(company).create({
                    "name": "企业初始化诊断角色",
                    "code": "init_data_04d_enterprise_domain_role",
                    "company_id": company.id,
                })
                version = self.env[
                    "sc.business.role.version"
                ].sudo().with_company(company).create({
                    "role_id": role.id,
                    "capability_group_line_ids": [(0, 0, {
                        "group_xmlid": (
                            "smart_construction_core.group_sc_cap_project_read"
                        ),
                    })],
                })
                version.action_publish()
                role.invalidate_recordset()
                self.assertTrue(role.current_version_id)
                Assignment = self.env[
                    "sc.user.role.assignment"
                ].sudo()
                assignment = Assignment.search([
                    ("role_id", "=", role.id),
                    ("user_id", "=", user.id),
                ], limit=1)
                if not assignment:
                    assignment = Assignment.create({
                        "role_id": role.id,
                        "version_id": version.id,
                        "user_id": user.id,
                    })
                if assignment.state != "active":
                    assignment._apply_activation()
                assignment.invalidate_recordset()
                self.assertEqual(assignment.state, "active")
                role_before = evaluate_enterprise_initialization_domain(
                    authorized_env,
                    "D-05",
                    company,
                    allowed=True,
                )
                role_facts_before = {
                    fact["fact_id"]: fact["observed"]
                    for fact in role_before["facts"]
                }
                Role.with_company(company).create({
                    "name": "未发布企业角色",
                    "code": "init_data_04d_unpublished_role",
                    "company_id": company.id,
                })
                draft_target = Users.create({
                    "name": "企业初始化待生效授权人员",
                    "login": "init_data_04d_draft_assignment_target",
                    "email": "init-data-04d-draft@example.invalid",
                    "password": "Init-data-04d-draft-password",
                    "company_id": company.id,
                    "company_ids": [(6, 0, [company.id])],
                    "groups_id": [(6, 0, [base_group.id])],
                    "sc_runtime_user_managed": True,
                })
                draft_assignment = Assignment.create({
                    "role_id": role.id,
                    "version_id": version.id,
                    "user_id": draft_target.id,
                })
                self.assertEqual(draft_assignment.state, "draft")
                role_after = evaluate_enterprise_initialization_domain(
                    authorized_env,
                    "D-05",
                    company,
                    allowed=True,
                )
                role_facts_after = {
                    fact["fact_id"]: fact["observed"]
                    for fact in role_after["facts"]
                }
                self.assertEqual(
                    role_facts_after["business_roles"]["published"],
                    role_facts_before["business_roles"]["published"],
                )
                self.assertEqual(
                    role_facts_after["business_roles"]["configured"],
                    role_facts_before["business_roles"]["configured"] + 1,
                )
                self.assertEqual(
                    role_facts_after["role_assignments"],
                    role_facts_before["role_assignments"],
                )

                executive_group = self.env.ref(
                    "smart_construction_core."
                    "group_sc_cap_executive_approver"
                ).sudo()
                original_users = set(executive_group.users.ids)
                executive_group.write({
                    "users": [(6, 0, [
                        self.env.ref("base.user_admin").id,
                        user.id,
                    ])],
                })
                Policy = self.env["sc.approval.policy"].sudo()
                existing_models = set(Policy.search([]).mapped(
                    "target_model"
                ))
                target_model = next(
                    model
                    for model, _label in Policy.BUSINESS_MODEL_SELECTION
                    if model not in existing_models
                )
                policy = Policy.create({
                    "name": "企业初始化领域审批事实",
                    "code": "init_data_04d_enterprise_domain_policy",
                    "target_model": target_model,
                    "company_id": company.id,
                    "approval_required": True,
                    "mode": "single",
                    "active": True,
                    "step_ids": [(0, 0, {
                        "name": "企业初始化审批事实步骤",
                        "approval_scope_key": "executive",
                        "active": True,
                        "sequence": 10,
                    })],
                })
                self.assertTrue(policy)

                expected_ready = {
                    "D-01",
                    "D-02",
                    "D-03",
                    "D-04",
                    "D-05",
                    "D-06",
                }
                actual = {
                    domain_id: evaluate_enterprise_initialization_domain(
                        authorized_env,
                        domain_id,
                        company,
                        allowed=True,
                    )
                    for domain_id in expected_ready
                }
                self.assertEqual(
                    {
                        domain_id: row["status"]
                        for domain_id, row in actual.items()
                    },
                    {
                        domain_id: "ready"
                        for domain_id in expected_ready
                    },
                )
                later_domains = {
                    domain_id: evaluate_enterprise_initialization_domain(
                        authorized_env,
                        domain_id,
                        company,
                        allowed=True,
                    )
                    for domain_id in (
                        "D-07", "D-08", "D-09",
                        "D-10", "D-11", "D-12",
                    )
                }
                self.assertTrue(all(
                    row["facts"]
                    and "ui_contract" not in json.dumps(
                        row,
                        ensure_ascii=False,
                    )
                    for row in later_domains.values()
                ))
                actionless = {
                    domain_id: row["actions"]
                    for domain_id, row in actual.items()
                    if not row["actions"] or not all(
                        action["target"]["action_id"] > 0
                        and action["target"]["action_xmlid"]
                        for action in row["actions"]
                    )
                }
                self.assertFalse(actionless, actionless)
                approval_payload = json.dumps(
                    actual["D-06"],
                    ensure_ascii=False,
                )
                self.assertNotIn('"user_ids"', approval_payload)
                self.assertNotIn('"records"', approval_payload)

                with self.env.cr.savepoint() as approval_effective_fixture:
                    try:
                        used_models = set(Policy.search([]).mapped(
                            "target_model"
                        ))
                        override_model = next(
                            model
                            for model, _label in Policy.BUSINESS_MODEL_SELECTION
                            if model not in used_models
                        )
                        shared_rule = Policy.create({
                            "name": "共享审批覆盖对账",
                            "code": "init_data_04d_shared_override_probe",
                            "target_model": override_model,
                            "company_id": False,
                            "approval_required": True,
                            "mode": "single",
                            "active": True,
                            "step_ids": [(0, 0, {
                                "name": "共享规则步骤",
                                "approval_scope_key": "executive",
                                "active": True,
                                "sequence": 10,
                            })],
                        })
                        local_rule = Policy.create({
                            "name": "公司审批覆盖对账",
                            "code": "init_data_04d_local_override_probe",
                            "target_model": override_model,
                            "company_id": company.id,
                            "approval_required": False,
                            "mode": "none",
                            "active": True,
                            "step_ids": [(0, 0, {
                                "name": "公司规则步骤",
                                "approval_scope_key": "executive",
                                "active": True,
                                "sequence": 10,
                            })],
                        })
                        self.assertTrue(shared_rule and local_rule)
                        before_effective = {
                            fact["fact_id"]: fact["observed"]
                            for fact in actual["D-06"]["facts"]
                        }
                        closed_override = (
                            evaluate_enterprise_initialization_domain(
                                authorized_env,
                                "D-06",
                                company,
                                allowed=True,
                            )
                        )
                        closed_policy_fact = next(
                            fact for fact in closed_override["facts"]
                            if fact["fact_id"] == "approval_policies"
                        )["observed"]
                        self.assertEqual(
                            closed_policy_fact["configured_total"],
                            before_effective["approval_policies"][
                                "configured_total"
                            ] + 2,
                        )
                        self.assertEqual(
                            closed_policy_fact["effective_total"],
                            before_effective["approval_policies"][
                                "effective_total"
                            ] + 1,
                        )
                        self.assertEqual(
                            closed_policy_fact["effective_enabled"],
                            before_effective["approval_policies"][
                                "effective_enabled"
                            ],
                        )

                        shared_definition = shared_rule.step_ids[:1].tier_definition_id
                        self.assertTrue(shared_definition)
                        self.env["tier.review"].sudo().create({
                            "model": override_model,
                            "res_id": 1,
                            "definition_id": shared_definition.id,
                            "status": "waiting",
                            "sequence": 1,
                            "requested_by": self.env.user.id,
                        })
                        in_flight_override = (
                            evaluate_enterprise_initialization_domain(
                                authorized_env,
                                "D-06",
                                company,
                                allowed=True,
                            )
                        )
                        in_flight_fact = next(
                            fact for fact in in_flight_override["facts"]
                            if fact["fact_id"] == "approval_in_flight"
                        )
                        self.assertGreaterEqual(
                            in_flight_fact["observed"],
                            before_effective["approval_in_flight"] + 1,
                        )

                        local_rule.write({
                            "approval_required": True,
                            "mode": "single",
                        })
                        local_override = (
                            evaluate_enterprise_initialization_domain(
                                authorized_env,
                                "D-06",
                                company,
                                allowed=True,
                            )
                        )
                        local_policy_fact = next(
                            fact for fact in local_override["facts"]
                            if fact["fact_id"] == "approval_policies"
                        )["observed"]
                        self.assertEqual(
                            local_policy_fact["effective_enabled"],
                            before_effective["approval_policies"][
                                "effective_enabled"
                            ] + 1,
                        )
                    finally:
                        approval_effective_fixture.rollback()
                        self.env.invalidate_all()

                executive_group.write({"users": [(6, 0, [])]})
                misconfigured = evaluate_enterprise_initialization_domain(
                    authorized_env,
                    "D-06",
                    company,
                    allowed=True,
                )
                self.assertEqual(misconfigured["status"], "misconfigured")
                self.assertTrue(any(
                    issue["code"] == "INITIALIZATION_FACT_INVALID"
                    and issue["fact_id"] == "approval_execution"
                    for issue in misconfigured["issues"]
                ))
                executive_group.write({
                    "users": [(6, 0, sorted(original_users))],
                })
            finally:
                initialization_fixture.rollback()
                self.env.invalidate_all()

    def _assert_enterprise_initialization_applicability(self):
        from types import SimpleNamespace

        from ..services.enterprise_initialization_diagnosis import (
            evaluate_enterprise_initialization_domain,
        )
        from odoo.addons.smart_core.core import (
            unified_page_contract_v2_assembler as page_assembler,
        )
        from odoo.addons.smart_core.handlers.ui_contract_v2 import (
            UiContractV2Handler,
        )
        from odoo.addons.smart_core.handlers import (
            ui_contract_v2 as ui_contract_handler,
        )
        from odoo.addons.smart_construction_scene.models import (
            enterprise_initialization_diagnosis as scene_diagnosis,
        )
        from odoo.addons.smart_construction_scene.services import (
            tenant_scene_activation,
        )
        from odoo.addons.smart_construction_scene.services.business_scene_enablement import (
            BUSINESS_PREFIX,
            BUSINESS_SCOPE,
        )

        company = self.env.company
        scene_model = self.env[
            "sc.enterprise.initialization.diagnosis"
        ]
        installed_surface = load_maintained_runtime_surface(self.env)

        def enablement_reader(
            selected,
            *,
            menu_enabled=True,
            center_enabled=True,
        ):
            selected = set(selected)

            def reader(_env, _company_id, keys):
                values = {}
                for key in keys:
                    if key.startswith(BUSINESS_PREFIX):
                        values[key] = key[len(BUSINESS_PREFIX):] in selected
                    elif key.startswith("business.menu.v1:"):
                        values[key] = menu_enabled
                    elif key.startswith("business.center.v1:"):
                        values[key] = center_enabled
                return values

            return reader

        def evaluate(
            domain_id,
            selected,
            *,
            provider_models=None,
        ):
            selected_keys = tuple(sorted(selected))
            models_by_scene = {
                key: tuple(value)
                for key, value in (provider_models or {}).items()
            }

            def business_scope(_model, _company):
                return {
                    "scene_keys": selected_keys,
                    "models": tuple(sorted({
                        model_name
                        for scene_key in selected_keys
                        for model_name in models_by_scene.get(
                            scene_key,
                            (),
                        )
                    })),
                }

            with patch.object(
                type(scene_model),
                "_company_business_scope",
                new=business_scope,
            ):
                return evaluate_enterprise_initialization_domain(
                    self.env,
                    domain_id,
                    company,
                    allowed=True,
                )

        def facts(result):
            return {
                row["fact_id"]: row
                for row in result["facts"]
            }

        # No company-enabled business means dictionary types are not demanded.
        disabled = evaluate("D-07", ())
        self.assertEqual(
            facts(disabled)["required_dictionary_types"]["state"],
            "not_applicable",
        )
        project_dictionary = evaluate(
            "D-07",
            {"project.initiation"},
            provider_models={
                "project.initiation": ("project.project",),
            },
        )
        required_dictionary = facts(
            project_dictionary
        )["required_dictionary_types"]
        self.assertIn(
            "project.project",
            required_dictionary["observed"]["consumer_models"],
            required_dictionary["observed"],
        )
        self.assertIn(
            "project_type",
            required_dictionary["observed"]["consumer_fields"],
            required_dictionary["observed"],
        )
        self.assertIn(
            "project_category",
            required_dictionary["observed"]["consumer_fields"],
            required_dictionary["observed"],
        )

        # Cost stage requirements are owned by D-11 and cannot make D-08 fail.
        cost_disabled = evaluate("D-08", ())
        self.assertEqual(cost_disabled["status"], "not_applicable")
        with self.env.cr.savepoint() as cost_fixture:
            try:
                self.env[
                    "sc.project.stage.requirement.item"
                ].sudo().search([]).write({"active": False})
                cost_enabled = evaluate("D-08", {"cost.budgeting"})
                self.assertNotIn(
                    "stage_requirements",
                    facts(cost_enabled),
                )
                self.assertEqual(
                    cost_enabled["status"],
                    "ready",
                )
            finally:
                cost_fixture.rollback()
                self.env.invalidate_all()

        # Material business with no catalog is not configured, not inapplicable.
        material_disabled = evaluate("D-09", ())
        self.assertEqual(material_disabled["status"], "not_applicable")
        material_disabled_facts = facts(material_disabled)
        self.assertEqual(
            material_disabled_facts["warehouses"]["requirement"],
            "当前未启用库存业务，无需配置仓库及库位。",
        )
        self.assertEqual(
            material_disabled_facts["internal_locations"]["requirement"],
            "当前未启用库存业务，无需配置仓库及库位。",
        )
        self.assertEqual(material_disabled["actions"], [])
        with self.env.cr.savepoint() as material_fixture:
            try:
                self.env["sc.material.catalog"].sudo().search([
                    ("company_id", "=", company.id),
                ]).write({"active": False})
                material_enabled = evaluate(
                    "D-09",
                    {"supply.inventory"},
                )
                self.assertEqual(
                    facts(material_enabled)["material_catalog"]["state"],
                    "missing",
                )
                self.assertEqual(
                    material_enabled["status"],
                    "not_configured",
                )
                procurement_only = evaluate(
                    "D-09",
                    {"supply.procurement"},
                )
                procurement_facts = facts(procurement_only)
                self.assertEqual(
                    procurement_facts["warehouses"]["state"],
                    "not_applicable",
                )
                self.assertEqual(
                    procurement_facts["internal_locations"]["state"],
                    "not_applicable",
                )
                self.assertEqual(
                    procurement_facts["warehouses"]["requirement"],
                    "当前未启用库存业务，无需配置仓库及库位。",
                )
                self.assertEqual(
                    procurement_facts["material_catalog"]["state"],
                    "missing",
                )
                self.assertFalse(
                    {
                        "stock.action_warehouse_form",
                        "stock.action_location_form",
                    }.intersection(
                        action["target"]["action_xmlid"]
                        for action in procurement_only["actions"]
                    )
                )
            finally:
                material_fixture.rollback()
                self.env.invalidate_all()

        # Payment account is a document fact, not a company initialization fact.
        with patch.object(
            type(self.env["account.account"]),
            "search",
            side_effect=AssertionError("unexpected account query"),
        ), patch.object(
            type(self.env["account.journal"]),
            "search",
            side_effect=AssertionError("unexpected journal query"),
        ), patch.object(
            type(self.env["account.tax"]),
            "search",
            side_effect=AssertionError("unexpected tax query"),
        ):
            finance_disabled = evaluate("D-10", ())
        self.assertEqual(finance_disabled["status"], "not_applicable")
        finance_disabled_facts = facts(finance_disabled)
        self.assertEqual(
            finance_disabled_facts["journals"]["action_key"],
            "account.journal",
        )
        self.assertEqual(
            finance_disabled_facts["taxes"]["action_key"],
            "account.tax",
        )
        self.assertEqual(finance_disabled["actions"], [])
        finance_enabled = evaluate(
            "D-10",
            {"finance.payment_approval"},
        )
        self.assertNotIn("payment_account", facts(finance_enabled))
        self.assertNotEqual(
            finance_enabled["status"],
            "runtime_dependent",
        )

        # Empty project data is recorded as not configured without claiming
        # that the project creation or lifecycle services are misconfigured.
        with self.env.cr.savepoint() as project_fixture:
            try:
                Project = self.env["project.project"].sudo()
                Project.with_context(active_test=False).search([
                    ("company_id", "=", company.id),
                ]).write({"active": False})
                self.env[
                    "sc.project.stage.requirement.item"
                ].sudo().search([]).write({"active": False})
                project_disabled = evaluate("D-11", ())
                self.assertEqual(
                    project_disabled["status"],
                    "not_applicable",
                )
                project_enabled = evaluate(
                    "D-11",
                    {"project.initiation"},
                )
                project_facts = facts(project_enabled)
                self.assertEqual(
                    project_facts["existing_projects"]["state"],
                    "missing",
                )
                self.assertEqual(
                    project_facts["project_member_scopes"]["state"],
                    "not_applicable",
                )
                self.assertEqual(
                    project_facts["stage_requirements"]["state"],
                    "not_applicable",
                )
                self.assertEqual(
                    project_enabled["status"],
                    "not_configured",
                )
            finally:
                project_fixture.rollback()
                self.env.invalidate_all()

        if "sc.scene.company.enablement" not in self.env:
            return

        with patch.object(
            tenant_scene_activation,
            "read_tenant_enablements",
            side_effect=enablement_reader({"project.initiation"}),
        ):
            enabled_business_scope = (
                scene_model._company_business_scope(company)
            )
        self.assertIn(
            "project.initiation",
            enabled_business_scope["scene_keys"],
        )
        self.assertIn(
            "project.project",
            enabled_business_scope["models"],
        )

        # D-12 uses the installed declaration and DB-resolved menu identity,
        # while the published snapshot remains an independent fact.
        project_scene = next(
            row for row in installed_surface["scenarios"]
            if row.get("key") == "project.initiation"
        )
        project_binding = next(
            row for row in project_scene.get("bindings") or []
            if row.get("menu_key")
        )
        menu_key = project_binding["menu_key"]
        installed_index, _by_id, _by_action = runtime_menu_scope(
            self.env,
            installed_surface,
        )
        current_menu_id = int(
            installed_index[menu_key].get("menu_id") or 0
        )
        self.assertGreater(current_menu_id, 0)

        def one_scene_surface(scene_key, runtime_scope):
            scene = next(
                row for row in installed_surface["scenarios"]
                if row.get("key") == scene_key
            )
            return {
                "schema": installed_surface.get("schema"),
                "centers": deepcopy(
                    installed_surface.get("centers") or []
                ),
                "scenarios": [deepcopy(scene)],
                "runtime_scope": runtime_scope,
            }

        one_scene_installed = one_scene_surface(
            "project.initiation",
            "maintained_draft",
        )
        one_scene_published = deepcopy(one_scene_installed)
        one_scene_published["runtime_scope"] = "published_release"
        stale_menu_id = (
            11 if current_menu_id != 11
            else 22 if current_menu_id != 22
            else current_menu_id + 1000
        )
        one_scene_published["scenarios"][0]["bindings"] = [{
            "menu_key": "menu:%s" % stale_menu_id,
            "menu_id": stale_menu_id,
            "center_key": project_binding.get("center_key"),
            "center_name": project_binding.get("center_name"),
            "center_sequence": project_binding.get("center_sequence"),
            "source_db": "published-source",
        }]

        def evaluate_scene(
            *,
            domain_id="D-12",
            installed=None,
            published=None,
            selected=(),
            menu_enabled=True,
            visible_menu_ids=(),
            count_page_production=False,
        ):
            page_calls = []

            def forbid_page_production(*args, **kwargs):
                del args, kwargs
                page_calls.append("page")
                raise AssertionError("D-12 must not produce page contracts")

            with patch.object(
                scene_diagnosis,
                "load_maintained_runtime_surface",
                return_value=installed,
            ), patch.object(
                scene_diagnosis,
                "load_published_runtime_surface",
                return_value=published,
            ), patch.object(
                tenant_scene_activation,
                "read_tenant_enablements",
                side_effect=enablement_reader(
                    selected,
                    menu_enabled=menu_enabled,
                ),
            ), patch.object(
                type(self.env["ir.ui.menu"]),
                "_visible_menu_ids",
                return_value=set(visible_menu_ids),
            ), patch.object(
                UiContractV2Handler,
                "handle",
                side_effect=forbid_page_production,
            ), patch.object(
                page_assembler,
                "assemble_unified_page_contract_v2",
                side_effect=forbid_page_production,
            ), patch.object(
                ui_contract_handler,
                "assemble_unified_page_contract_v2",
                side_effect=forbid_page_production,
            ):
                result = evaluate_enterprise_initialization_domain(
                    self.env,
                    domain_id,
                    company,
                    allowed=True,
                )
            if count_page_production:
                self.assertEqual(page_calls, [])
            return result

        published_not_installed = evaluate_scene(
            installed={
                "schema": one_scene_installed.get("schema"),
                "centers": [],
                "scenarios": [],
                "runtime_scope": "maintained_draft",
            },
            published=one_scene_published,
            selected={"project.initiation"},
            visible_menu_ids={current_menu_id},
        )
        self.assertEqual(
            facts(published_not_installed)["installed_scenes"]["state"],
            "missing",
        )
        self.assertEqual(
            published_not_installed["status"],
            "not_configured",
        )

        published_finance_only = one_scene_surface(
            "finance.payment_approval",
            "published_release",
        )
        identity_mismatch = evaluate_scene(
            installed=one_scene_installed,
            published=published_finance_only,
            selected={
                "project.initiation",
                "finance.payment_approval",
            },
            visible_menu_ids={current_menu_id},
        )
        mismatch_facts = facts(identity_mismatch)
        self.assertEqual(
            mismatch_facts["company_enabled_scenes"]["observed"],
            0,
        )
        self.assertEqual(
            mismatch_facts["authorized_scenes"]["observed"],
            0,
        )
        self.assertEqual(
            mismatch_facts["renderable_scenes"]["observed"],
            {
                "renderable": 0,
                "runtime_dependent": 0,
                "authorized": 0,
            },
        )
        self.assertNotEqual(identity_mismatch["status"], "ready")

        empty_published = {
            "schema": installed_surface.get("schema"),
            "centers": [],
            "scenarios": [],
            "runtime_scope": "published_release",
        }
        empty_published_result = evaluate_scene(
            installed=one_scene_installed,
            published=empty_published,
            selected={"project.initiation"},
            visible_menu_ids={current_menu_id},
        )
        empty_published_facts = facts(empty_published_result)
        self.assertEqual(
            empty_published_facts["authorized_scenes"]["observed"],
            0,
        )
        self.assertEqual(
            empty_published_facts["renderable_scenes"]["observed"],
            {
                "renderable": 0,
                "runtime_dependent": 0,
                "authorized": 0,
            },
        )
        self.assertEqual(
            empty_published_result["status"],
            "not_configured",
        )

        with self.env.cr.savepoint() as project_scene_fixture:
            try:
                Project = self.env["project.project"].sudo()
                Project.with_context(active_test=False).search([
                    ("company_id", "=", company.id),
                ]).write({"active": False})
                project_manager_group = self.env.ref(
                    "smart_construction_core."
                    "group_sc_cap_project_manager"
                ).sudo()
                admin = self.env.ref("base.user_admin").sudo()
                project_manager_group.write({
                    "users": [(6, 0, [admin.id])],
                })
                Stage = self.env["project.project.stage"].sudo()
                if not Stage.search([]):
                    Stage.create({"name": "企业初始化项目阶段"})
                project = Project.create({
                    "name": "企业初始化历史项目",
                    "company_id": company.id,
                    "user_id": admin.id,
                })

                complete_project = evaluate_scene(
                    domain_id="D-11",
                    installed=one_scene_installed,
                    published=one_scene_published,
                    selected={"project.initiation"},
                    visible_menu_ids={current_menu_id},
                )
                self.assertEqual(
                    facts(complete_project)[
                        "project_member_scopes"
                    ]["state"],
                    "missing",
                )
                self.assertEqual(
                    complete_project["status"],
                    "not_configured",
                )
                self.env[
                    "sc.project.member.assignment"
                ].sudo().create({
                    "project_id": project.id,
                    "user_id": admin.id,
                })
                complete_project = evaluate_scene(
                    domain_id="D-11",
                    installed=one_scene_installed,
                    published=one_scene_published,
                    selected={"project.initiation"},
                    visible_menu_ids={current_menu_id},
                )
                self.assertEqual(
                    facts(complete_project)[
                        "project_member_scopes"
                    ]["state"],
                    "satisfied",
                )
                self.assertEqual(
                    complete_project["status"],
                    "ready",
                )

                with patch.object(
                    type(Project),
                    "search",
                    side_effect=AssertionError(
                        "D-11 must not query historical projects "
                        "when project business is disabled"
                    ),
                ), patch.object(
                    type(Stage),
                    "search",
                    side_effect=AssertionError(
                        "D-11 must not query stages "
                        "when project business is disabled"
                    ),
                ), patch.object(
                    type(self.env["sc.project.member.assignment"]),
                    "search",
                    side_effect=AssertionError(
                        "D-11 must not query project member scopes "
                        "when project business is disabled"
                    ),
                ):
                    disabled_project = evaluate_scene(
                        domain_id="D-11",
                        installed=one_scene_installed,
                        published=one_scene_published,
                        selected=(),
                        visible_menu_ids={current_menu_id},
                    )
                self.assertEqual(
                    disabled_project["status"],
                    "not_applicable",
                )

                unpublished_project = evaluate_scene(
                    domain_id="D-11",
                    installed=one_scene_installed,
                    published=empty_published,
                    selected={"project.initiation"},
                    visible_menu_ids={current_menu_id},
                )
                self.assertEqual(
                    unpublished_project["status"],
                    "not_applicable",
                )

                Stage.with_context(
                    active_test=False,
                ).search([]).write({"active": False})
                non_project_published = evaluate_scene(
                    domain_id="D-11",
                    installed=one_scene_installed,
                    published=published_finance_only,
                    selected={
                        "project.initiation",
                        "finance.payment_approval",
                    },
                    visible_menu_ids={current_menu_id},
                )
                self.assertEqual(
                    non_project_published["status"],
                    "not_applicable",
                )

                Stage.with_context(
                    active_test=False,
                ).search([]).write({"active": True})
                project.write({"active": False})
                empty_project = evaluate_scene(
                    domain_id="D-11",
                    installed=one_scene_installed,
                    published=one_scene_published,
                    selected={"project.initiation"},
                    visible_menu_ids={current_menu_id},
                )
                self.assertEqual(
                    facts(empty_project)["existing_projects"]["state"],
                    "missing",
                )
                self.assertEqual(
                    empty_project["status"],
                    "not_configured",
                )
            finally:
                project_scene_fixture.rollback()
                self.env.invalidate_all()

        menu_disabled = evaluate_scene(
            installed=one_scene_installed,
            published=one_scene_published,
            selected={"project.initiation"},
            menu_enabled=False,
            visible_menu_ids={current_menu_id},
        )
        self.assertEqual(
            facts(menu_disabled)["company_enabled_scenes"]["state"],
            "missing",
        )

        stale_identity = evaluate_scene(
            installed=one_scene_installed,
            published=one_scene_published,
            selected={"project.initiation"},
            visible_menu_ids={stale_menu_id},
        )
        self.assertEqual(
            facts(stale_identity)["authorized_scenes"]["state"],
            "missing",
        )

        resolved_identity = evaluate_scene(
            installed=one_scene_installed,
            published=one_scene_published,
            selected={"project.initiation"},
            visible_menu_ids={current_menu_id},
            count_page_production=True,
        )
        self.assertEqual(
            facts(resolved_identity)["authorized_scenes"]["state"],
            "satisfied",
        )

        partial_locations = []
        partial_actions = set()
        partial_scene_keys = set()
        for location in installed_index.values():
            placements = scene_model._locations(location)
            if not placements:
                continue
            menu_id = int(location.get("menu_id") or 0)
            menu = self.env["ir.ui.menu"].sudo().browse(
                menu_id
            ).exists()
            action = menu.action if menu else False
            scene_key = placements[0].get("scenario_key")
            if not (
                scene_key
                and action
                and action.id not in partial_actions
                and scene_key not in partial_scene_keys
            ):
                continue
            partial_actions.add(action.id)
            partial_scene_keys.add(scene_key)
            partial_locations.append({
                "scene_key": scene_key,
                "menu_id": menu_id,
                "action_id": action.id,
                "location": {
                    "menu_id": menu_id,
                    "scenario_locations": [{
                        "scenario_key": scene_key,
                        "company_center_enabled": True,
                        "company_menu_enabled": True,
                    }],
                },
            })
            if len(partial_locations) == 2:
                break
        self.assertEqual(len(partial_locations), 2)
        renderable_action_id = partial_locations[0]["action_id"]
        partial_keys = {
            row["scene_key"]
            for row in partial_locations
        }
        partial_scope = {
            "installed_surface": {},
            "published_surface": {},
            "published_keys": partial_keys,
            "installed_keys": partial_keys,
            "index": {},
            "scoped_index": {
                row["scene_key"]: row["location"]
                for row in partial_locations
            },
            "company_enabled": {},
            "choices": {},
            "enabled_keys": partial_keys,
        }
        with patch.object(
            type(scene_model),
            "_company_delivery_scope",
            return_value=partial_scope,
        ), patch.object(
            type(scene_model),
            "_action_renderability",
            side_effect=lambda action: (
                "renderable"
                if action.id == renderable_action_id
                else "runtime_dependent"
            ),
        ), patch.object(
            type(self.env["ir.ui.menu"]),
            "_visible_menu_ids",
            return_value={
                row["menu_id"]
                for row in partial_locations
            },
        ):
            partially_deliverable = (
                scene_model._evaluate_scenario_domain(company)
            )
        renderable_fact = facts(
            partially_deliverable
        )["renderable_scenes"]
        self.assertEqual(
            renderable_fact["observed"],
            {
                "renderable": 1,
                "runtime_dependent": 1,
                "authorized": 2,
            },
        )
        self.assertIn(
            "部分具备交付能力",
            renderable_fact["requirement"],
        )
        self.assertNotIn(
            "均可交付",
            renderable_fact["requirement"],
        )

        guard_calls = []

        def forbid_page_production(*args, **kwargs):
            del args, kwargs
            guard_calls.append("ui_contract_v2")
            raise AssertionError("D-12 must not produce page contracts")

        with patch.object(
            ui_contract_handler,
            "assemble_unified_page_contract_v2",
            side_effect=forbid_page_production,
        ):
            with self.assertRaisesRegex(
                AssertionError,
                "D-12 must not produce page contracts",
            ):
                ui_contract_handler.assemble_unified_page_contract_v2({})
        self.assertEqual(guard_calls, ["ui_contract_v2"])

        self.assertEqual(
            scene_model._action_renderability(SimpleNamespace(
                _name="ir.actions.act_window",
                views=[],
                view_mode="tree",
                view_id=False,
            )),
            "invalid",
        )

    def _assert_consecutive_same_group_steps_coalesce(self):
        Policy = self.env['sc.approval.policy'].sudo()
        executive_group = self.env.ref(
            'smart_construction_core.group_sc_cap_executive_approver'
        ).sudo()
        finance_group = self.env.ref(
            'smart_construction_core.group_sc_cap_finance_manager'
        ).sudo()
        original_users = {
            executive_group.id: set(executive_group.users.ids),
            finance_group.id: set(finance_group.users.ids),
        }
        admin = self.env.ref('base.user_admin').sudo()
        company = self.env.company
        policy_code = 'init_data_04c_consecutive_group_probe'
        with self.env.cr.savepoint() as chain_fixture:
            executive_group.write({'users': [(6, 0, [admin.id])]})
            finance_group.write({'users': [(6, 0, [admin.id])]})
            policy = Policy.create({
                'name': '连续同组审批归并检查',
                'code': policy_code,
                'target_model': 'project.project',
                'company_id': company.id,
                'approval_required': True,
                'mode': 'linear',
                'step_ids': [
                    (0, 0, {
                        'name': '执行组审核一',
                        'sequence': 10,
                        'approval_scope_key': 'executive',
                    }),
                    (0, 0, {
                        'name': '执行组审核二',
                        'sequence': 20,
                        'approval_scope_key': 'executive',
                    }),
                ],
            })
            steps = policy.step_ids.sorted('sequence')
            self.assertEqual(len(steps), 2)
            self.assertEqual(steps[0].tier_definition_id, steps[1].tier_definition_id)
            self.assertTrue(steps[0].tier_definition_id.active)

            project = self.env['project.project'].sudo().create({
                'name': '连续同组审批项目',
                'company_id': company.id,
            })
            reviews = project.request_validation()
            self.assertEqual(len(reviews), 1)
            self.assertEqual(reviews.definition_id, steps[0].tier_definition_id)

            steps[1].write({'approval_scope_key': 'finance_manager'})
            self.assertNotEqual(
                steps[0].tier_definition_id,
                steps[1].tier_definition_id,
            )
            chain_fixture.rollback()

        self.assertFalse(Policy.search([('code', '=', policy_code)]))
        self.assertEqual(
            set(self.env.ref(
                'smart_construction_core.group_sc_cap_executive_approver'
            ).sudo().users.ids),
            original_users[executive_group.id],
        )
        self.assertEqual(
            set(self.env.ref(
                'smart_construction_core.group_sc_cap_finance_manager'
            ).sudo().users.ids),
            original_users[finance_group.id],
        )

    def _policy_tier_definitions(self, policy, active_only=False):
        domain = [
            ('model', '=', policy.target_model),
            ('company_id', 'in', [False, policy.company_id.id]),
            ('name', '=like', policy.name + ' - %'),
        ]
        if active_only:
            domain.append(('active', '=', True))
        return self.env['tier.definition'].sudo().with_context(
            active_test=False,
        ).search(domain, order='sequence desc, id')

    def _assert_policy_sync_stable(self, policy, active_definition_ids):
        Step = self.env['sc.approval.step'].sudo().with_context(
            active_test=False,
        )
        steps = Step.search([('policy_id', '=', policy.id)])
        mapping = {step.id: step.tier_definition_id.id for step in steps}
        policy.sync_tier_definitions()
        policy.sync_tier_definitions()
        steps = Step.search([('policy_id', '=', policy.id)])
        self.assertEqual(
            {step.id: step.tier_definition_id.id for step in steps},
            mapping,
        )
        self.assertEqual(
            self._policy_tier_definitions(policy, active_only=True).ids,
            active_definition_ids,
        )

    def _assert_policy_review_chain(
        self,
        record,
        expected_group_ids,
        expected_reviewer_ids,
    ):
        with self.env.cr.savepoint() as review_fixture:
            record.invalidate_recordset()
            reviews = record.with_context(
                skip_check_state_condition=True,
            ).request_validation().sorted('sequence')
            self.assertEqual(len(reviews), len(expected_group_ids))
            self.assertEqual(
                reviews.mapped('sequence'),
                list(range(1, len(expected_group_ids) + 1)),
            )
            self.assertEqual(
                reviews.mapped('reviewer_group_id').ids,
                expected_group_ids,
            )
            self.assertEqual(
                [review.reviewer_ids.ids for review in reviews],
                [[reviewer_id] for reviewer_id in expected_reviewer_ids],
            )
            review_fixture.rollback()

    def _assert_consecutive_definitions_split_without_live_reviews(self):
        Policy = self.env['sc.approval.policy'].sudo()
        Step = self.env['sc.approval.step'].sudo().with_context(
            active_test=False,
        )
        Users = self.env['res.users'].sudo().with_context(
            no_reset_password=True,
        )
        executive_group = self.env.ref(
            'smart_construction_core.group_sc_cap_executive_approver'
        ).sudo()
        finance_group = self.env.ref(
            'smart_construction_core.group_sc_cap_finance_manager'
        ).sudo()
        original_users = {
            executive_group.id: set(executive_group.users.ids),
            finance_group.id: set(finance_group.users.ids),
        }
        company = self.env.company
        base_group = self.env.ref('base.group_user')
        project_group = self.env.ref('project.group_project_user')

        with self.env.cr.savepoint() as definition_fixture:
            executive_reviewer = Users.create({
                'name': '连续定义执行组审批人',
                'login': 'init_data_04c_definition_executive_reviewer',
                'company_id': company.id,
                'company_ids': [(6, 0, [company.id])],
                'groups_id': [(6, 0, [
                    base_group.id,
                    project_group.id,
                    executive_group.id,
                ])],
            })
            finance_reviewer = Users.create({
                'name': '连续定义财务组审批人',
                'login': 'init_data_04c_definition_finance_reviewer',
                'company_id': company.id,
                'company_ids': [(6, 0, [company.id])],
                'groups_id': [(6, 0, [
                    base_group.id,
                    project_group.id,
                    finance_group.id,
                ])],
            })
            executive_group.write({
                'users': [(6, 0, [executive_reviewer.id])],
            })
            finance_group.write({
                'users': [(6, 0, [finance_reviewer.id])],
            })

            with self.subTest(definition_change='reviewer_group'):
                with self.env.cr.savepoint() as group_fixture:
                    try:
                        policy = Policy.create({
                            'name': '无在途审批改组拆分',
                            'code': 'init_data_04c_definition_group_split',
                            'target_model': 'project.project',
                            'company_id': company.id,
                            'approval_required': True,
                            'mode': 'linear',
                            'step_ids': [
                                (0, 0, {
                                    'name': '执行组步骤一',
                                    'sequence': 10,
                                    'approval_scope_key': 'executive',
                                }),
                                (0, 0, {
                                    'name': '执行组步骤二',
                                    'sequence': 20,
                                    'approval_scope_key': 'executive',
                                }),
                            ],
                        })
                        steps = policy.step_ids.sorted('sequence')
                        self.assertEqual(
                            steps[0].tier_definition_id,
                            steps[1].tier_definition_id,
                        )
                        coalesced_definition = steps[0].tier_definition_id
                        self.assertTrue(coalesced_definition.active)
                        self.assertEqual(
                            coalesced_definition.reviewer_group_id,
                            executive_group,
                        )
                        self.assertEqual(
                            coalesced_definition.definition_domain,
                            '[]',
                        )
                        self.assertEqual(
                            coalesced_definition.sequence,
                            -1,
                        )
                        project = self.env['project.project'].sudo().create({
                            'name': '无在途审批改组前项目',
                            'company_id': company.id,
                        })
                        self._assert_policy_review_chain(
                            project,
                            [executive_group.id],
                            [executive_reviewer.id],
                        )

                        steps[1].write({
                            'approval_scope_key': 'finance_manager',
                        })
                        steps = Step.search(
                            [('policy_id', '=', policy.id)],
                        ).sorted('sequence')
                        self.assertNotEqual(
                            steps[0].tier_definition_id,
                            steps[1].tier_definition_id,
                        )
                        self.assertEqual(
                            steps[0].tier_definition_id,
                            coalesced_definition,
                        )
                        self.assertTrue(steps[0].tier_definition_id.active)
                        self.assertTrue(steps[1].tier_definition_id.active)
                        self.assertEqual(
                            steps[0].tier_definition_id.reviewer_group_id,
                            executive_group,
                        )
                        self.assertEqual(
                            steps[0].tier_definition_id.definition_domain,
                            '[]',
                        )
                        self.assertEqual(
                            steps[1].tier_definition_id.reviewer_group_id,
                            finance_group,
                        )
                        self.assertEqual(
                            steps[1].tier_definition_id.definition_domain,
                            '[]',
                        )
                        self.assertEqual(
                            [steps[0].tier_definition_id.sequence,
                             steps[1].tier_definition_id.sequence],
                            [-1, -2],
                        )
                        split_project = self.env[
                            'project.project'
                        ].sudo().create({
                            'name': '无在途审批改组后项目',
                            'company_id': company.id,
                        })
                        self._assert_policy_review_chain(
                            split_project,
                            [
                                executive_group.id,
                                finance_group.id,
                            ],
                            [
                                executive_reviewer.id,
                                finance_reviewer.id,
                            ],
                        )
                        self._assert_policy_sync_stable(
                            policy,
                            steps.mapped('tier_definition_id').ids,
                        )
                    finally:
                        group_fixture.rollback()

            with self.subTest(definition_change='amount_condition'):
                with self.env.cr.savepoint() as amount_fixture:
                    try:
                        policy = Policy.create({
                            'name': '无在途审批金额拆分',
                            'code': 'init_data_04c_definition_amount_split',
                            'target_model': 'sc.contract.event',
                            'company_id': company.id,
                            'approval_required': True,
                            'mode': 'linear',
                            'step_ids': [
                                (0, 0, {
                                    'name': '金额步骤一',
                                    'sequence': 10,
                                    'approval_scope_key': 'executive',
                                }),
                                (0, 0, {
                                    'name': '金额步骤二',
                                    'sequence': 20,
                                    'approval_scope_key': 'executive',
                                }),
                            ],
                        })
                        steps = policy.step_ids.sorted('sequence')
                        self.assertEqual(
                            steps[0].tier_definition_id,
                            steps[1].tier_definition_id,
                        )
                        steps[0].write({'amount_max': 99.0})
                        steps = Step.search(
                            [('policy_id', '=', policy.id)],
                        ).sorted('sequence')
                        steps[1].write({'amount_min': 100.0})
                        steps = Step.search(
                            [('policy_id', '=', policy.id)],
                        ).sorted('sequence')
                        self.assertNotEqual(
                            steps[0].tier_definition_id,
                            steps[1].tier_definition_id,
                        )
                        self.assertTrue(steps[0].tier_definition_id.active)
                        self.assertTrue(steps[1].tier_definition_id.active)
                        self.assertEqual(
                            steps[0].tier_definition_id.definition_domain,
                            "[('amount_impact', '<=', 99.0)]",
                        )
                        self.assertEqual(
                            steps[1].tier_definition_id.definition_domain,
                            "[('amount_impact', '>=', 100.0)]",
                        )
                        project = self.env['project.project'].sudo().create({
                            'name': '金额拆分费用项目',
                            'company_id': company.id,
                        })
                        low_event = self.env[
                            'sc.contract.event'
                        ].sudo().create({
                            'name': '低金额合同履约事件',
                            'event_type': 'design_change',
                            'project_id': project.id,
                            'amount_impact': 50.0,
                        })
                        high_event = self.env[
                            'sc.contract.event'
                        ].sudo().create({
                            'name': '高金额合同履约事件',
                            'event_type': 'design_change',
                            'project_id': project.id,
                            'amount_impact': 150.0,
                        })
                        self._assert_policy_review_chain(
                            low_event,
                            [executive_group.id],
                            [executive_reviewer.id],
                        )
                        self._assert_policy_review_chain(
                            high_event,
                            [executive_group.id],
                            [executive_reviewer.id],
                        )
                        self._assert_policy_sync_stable(
                            policy,
                            steps.mapped('tier_definition_id').ids,
                        )
                    finally:
                        amount_fixture.rollback()

            with self.subTest(definition_change='disable_reenable_delete'):
                with self.env.cr.savepoint() as active_fixture:
                    try:
                        policy = Policy.create({
                            'name': '无在途审批启停删除',
                            'code': 'init_data_04c_definition_active',
                            'target_model': 'project.project',
                            'company_id': company.id,
                            'approval_required': True,
                            'mode': 'linear',
                            'step_ids': [
                                (0, 0, {
                                    'name': '启停步骤一',
                                    'sequence': 10,
                                    'approval_scope_key': 'executive',
                                }),
                                (0, 0, {
                                    'name': '启停步骤二',
                                    'sequence': 20,
                                    'approval_scope_key': 'executive',
                                }),
                            ],
                        })
                        steps = policy.step_ids.sorted('sequence')
                        retained_definition = steps[0].tier_definition_id
                        self.assertEqual(
                            retained_definition,
                            steps[1].tier_definition_id,
                        )

                        steps[1].write({'active': False})
                        steps = Step.search(
                            [('policy_id', '=', policy.id)],
                        ).sorted('sequence')
                        self.assertEqual(
                            steps[0].tier_definition_id,
                            retained_definition,
                        )
                        self.assertTrue(retained_definition.active)
                        self.assertEqual(
                            self._policy_tier_definitions(
                                policy,
                                active_only=True,
                            ).ids,
                            [retained_definition.id],
                        )
                        disabled_project = self.env[
                            'project.project'
                        ].sudo().create({
                            'name': '停用步骤后审批项目',
                            'company_id': company.id,
                        })
                        self._assert_policy_review_chain(
                            disabled_project,
                            [executive_group.id],
                            [executive_reviewer.id],
                        )
                        self._assert_policy_sync_stable(
                            policy,
                            [retained_definition.id],
                        )

                        steps[1].write({'active': True})
                        steps = Step.search(
                            [('policy_id', '=', policy.id)],
                        ).sorted('sequence')
                        self.assertEqual(
                            steps[0].tier_definition_id,
                            steps[1].tier_definition_id,
                        )
                        self.assertEqual(
                            self._policy_tier_definitions(
                                policy,
                                active_only=True,
                            ).ids,
                            [retained_definition.id],
                        )

                        steps[1].write({'active': False})
                        steps = Step.search(
                            [('policy_id', '=', policy.id)],
                        ).sorted('sequence')
                        steps[1].unlink()
                        remaining = Step.search([
                            ('policy_id', '=', policy.id),
                        ])
                        self.assertEqual(len(remaining), 1)
                        self.assertEqual(
                            remaining.tier_definition_id,
                            retained_definition,
                        )
                        self.assertTrue(retained_definition.active)
                        self.assertEqual(
                            self._policy_tier_definitions(
                                policy,
                                active_only=True,
                            ).ids,
                            [retained_definition.id],
                        )
                        deleted_project = self.env[
                            'project.project'
                        ].sudo().create({
                            'name': '删除步骤后审批项目',
                            'company_id': company.id,
                        })
                        self._assert_policy_review_chain(
                            deleted_project,
                            [executive_group.id],
                            [executive_reviewer.id],
                        )
                        self._assert_policy_sync_stable(
                            policy,
                            [retained_definition.id],
                        )
                    finally:
                        active_fixture.rollback()

            with self.subTest(definition_change='sequence'):
                with self.env.cr.savepoint() as sequence_fixture:
                    try:
                        policy = Policy.create({
                            'name': '无在途审批重排',
                            'code': 'init_data_04c_definition_sequence',
                            'target_model': 'project.project',
                            'company_id': company.id,
                            'approval_required': True,
                            'mode': 'linear',
                            'step_ids': [
                                (0, 0, {
                                    'name': '重排执行组先',
                                    'sequence': 10,
                                    'approval_scope_key': 'executive',
                                }),
                                (0, 0, {
                                    'name': '重排财务组中',
                                    'sequence': 20,
                                    'approval_scope_key': 'finance_manager',
                                }),
                                (0, 0, {
                                    'name': '重排执行组后',
                                    'sequence': 30,
                                    'approval_scope_key': 'executive',
                                }),
                            ],
                        })
                        steps = policy.step_ids.sorted(
                            lambda step: (step.sequence, step.id),
                        )
                        self.assertEqual(
                            len(self._policy_tier_definitions(
                                policy,
                                active_only=True,
                            )),
                            3,
                        )
                        steps[1].write({'sequence': 5})
                        steps = Step.search(
                            [('policy_id', '=', policy.id)],
                        ).sorted(lambda step: (step.sequence, step.id))
                        definitions = self._policy_tier_definitions(
                            policy,
                            active_only=True,
                        )
                        self.assertEqual(len(definitions), 2)
                        self.assertEqual(
                            steps[0].tier_definition_id.reviewer_group_id,
                            finance_group,
                        )
                        self.assertEqual(
                            steps[1].tier_definition_id,
                            steps[2].tier_definition_id,
                        )
                        self.assertEqual(
                            steps[1].tier_definition_id.reviewer_group_id,
                            executive_group,
                        )
                        self.assertEqual(
                            [steps[0].tier_definition_id.sequence,
                             steps[1].tier_definition_id.sequence],
                            [-1, -2],
                        )
                        reordered_project = self.env[
                            'project.project'
                        ].sudo().create({
                            'name': '重排后审批项目',
                            'company_id': company.id,
                        })
                        self._assert_policy_review_chain(
                            reordered_project,
                            [
                                finance_group.id,
                                executive_group.id,
                            ],
                            [
                                finance_reviewer.id,
                                executive_reviewer.id,
                            ],
                        )
                        self._assert_policy_sync_stable(
                            policy,
                            definitions.ids,
                        )
                    finally:
                        sequence_fixture.rollback()

            definition_fixture.rollback()

        self.assertEqual(
            set(self.env.ref(
                'smart_construction_core.group_sc_cap_executive_approver'
            ).sudo().users.ids),
            original_users[executive_group.id],
        )
        self.assertEqual(
            set(self.env.ref(
                'smart_construction_core.group_sc_cap_finance_manager'
            ).sudo().users.ids),
            original_users[finance_group.id],
        )

    def _assert_review_actions_preserve_facts(
        self,
        record,
        review,
        actor,
    ):
        review.invalidate_recordset()
        record.invalidate_recordset()
        review_before = review.read([
            'status',
            'done_by',
            'reviewed_date',
        ])
        record_before = record.read([
            'validation_status',
        ])
        actor_record = record.with_env(self.env(user=actor, su=True))
        for method_name in ('validate_tier', 'reject_tier'):
            with self.assertRaisesRegex(
                UserError,
                '没有仍具备审批资格',
            ):
                getattr(actor_record, method_name)()
            review.invalidate_recordset()
            record.invalidate_recordset()
            self.assertEqual(
                review.read([
                    'status',
                    'done_by',
                    'reviewed_date',
                ]),
                review_before,
            )
            self.assertEqual(
                record.read([
                    'validation_status',
                ]),
                record_before,
            )

    def _assert_dynamic_reviewer_eligibility(self):
        Company = self.env['res.company'].sudo()
        Policy = self.env['sc.approval.policy'].sudo()
        Users = self.env['res.users'].sudo().with_context(
            no_reset_password=True,
        )
        first_group = self.env.ref(
            'smart_construction_core.group_sc_cap_executive_approver'
        ).sudo()
        second_group = self.env.ref(
            'smart_construction_core.group_sc_cap_finance_manager'
        ).sudo()
        project_manager_group = self.env.ref(
            'smart_construction_core.group_sc_cap_project_manager'
        ).sudo()
        original_users = {
            group.id: set(group.users.ids)
            for group in (
                first_group,
                second_group,
                project_manager_group,
            )
        }
        company = self.env.company
        base_group = self.env.ref('base.group_user')
        project_group = self.env.ref('project.group_project_user')

        with self.env.cr.savepoint() as eligibility_fixture:
            def reviewer(label, login):
                return Users.create({
                    'name': label,
                    'login': login,
                    'company_id': company.id,
                    'company_ids': [(6, 0, [company.id])],
                    'groups_id': [(6, 0, [
                        base_group.id,
                        project_group.id,
                    ])],
                })

            first_reviewer = reviewer(
                '动态资格第一审批人',
                'init_data_04c_dynamic_first_reviewer',
            )
            second_reviewer = reviewer(
                '动态资格第二审批人',
                'init_data_04c_dynamic_second_reviewer',
            )
            third_reviewer = reviewer(
                '动态资格第三审批人',
                'init_data_04c_dynamic_third_reviewer',
            )
            observer = reviewer(
                '动态资格观察人',
                'init_data_04c_dynamic_observer',
            )
            owner_one = reviewer(
                '动态资格原项目负责人',
                'init_data_04c_dynamic_owner_one',
            )
            owner_two = reviewer(
                '动态资格新项目负责人',
                'init_data_04c_dynamic_owner_two',
            )

            with self.subTest(eligibility_change='project_owner'):
                with self.env.cr.savepoint() as owner_fixture:
                    try:
                        project_manager_group.write({
                            'users': [(6, 0, [
                                owner_one.id,
                                owner_two.id,
                            ])],
                        })
                        Policy.create({
                            'name': '在途项目负责人变化',
                            'code': 'init_data_04c_dynamic_project_owner',
                            'target_model': 'project.project',
                            'company_id': company.id,
                            'approval_required': True,
                            'mode': 'single',
                            'step_ids': [(0, 0, {
                                'name': '项目负责人审批',
                                'approval_scope_key': 'project_manager',
                            })],
                        })
                        owner_project = self.env[
                            'project.project'
                        ].sudo().create({
                            'name': '在途项目负责人变化项目',
                            'company_id': company.id,
                            'user_id': owner_one.id,
                        })
                        owner_review = owner_project.with_context(
                            skip_check_state_condition=True,
                        ).request_validation()
                        self.assertEqual(
                            owner_review.reviewer_ids,
                            owner_one,
                        )
                        owner_project.with_context(
                            skip_validation_check=True,
                        ).write({'user_id': owner_two.id})
                        self._assert_review_actions_preserve_facts(
                            owner_project,
                            owner_review,
                            owner_one,
                        )
                        owner_review.invalidate_recordset()
                        self.assertEqual(
                            owner_review.reviewer_ids,
                            owner_one,
                        )
                    finally:
                        owner_fixture.rollback()

            with self.subTest(eligibility_change='user_inactive'):
                with self.env.cr.savepoint() as inactive_fixture:
                    try:
                        first_group.write({
                            'users': [(6, 0, [first_reviewer.id])],
                        })
                        Policy.create({
                            'name': '在途审批人停用',
                            'code': 'init_data_04c_dynamic_inactive',
                            'target_model': 'project.project',
                            'company_id': company.id,
                            'approval_required': True,
                            'mode': 'single',
                            'step_ids': [(0, 0, {
                                'name': '审批人停用步骤',
                                'approval_scope_key': 'executive',
                            })],
                        })
                        inactive_project = self.env[
                            'project.project'
                        ].sudo().create({
                            'name': '在途审批人停用项目',
                            'company_id': company.id,
                        })
                        inactive_review = inactive_project.with_context(
                            skip_check_state_condition=True,
                        ).request_validation()
                        self.assertEqual(
                            inactive_review.reviewer_ids,
                            first_reviewer,
                        )
                        first_reviewer.write({'active': False})
                        self._assert_review_actions_preserve_facts(
                            inactive_project,
                            inactive_review,
                            observer,
                        )
                        inactive_review.with_context(
                            active_test=False,
                        ).invalidate_recordset()
                        self.assertEqual(
                            inactive_review.with_context(
                                active_test=False,
                            ).reviewer_ids,
                            first_reviewer,
                        )
                    finally:
                        inactive_fixture.rollback()

            with self.subTest(eligibility_change='role_revoked'):
                with self.env.cr.savepoint() as role_fixture:
                    try:
                        first_group.write({
                            'users': [(6, 0, [first_reviewer.id])],
                        })
                        Policy.create({
                            'name': '在途审批角色撤销',
                            'code': 'init_data_04c_dynamic_role',
                            'target_model': 'project.project',
                            'company_id': company.id,
                            'approval_required': True,
                            'mode': 'single',
                            'step_ids': [(0, 0, {
                                'name': '审批角色撤销步骤',
                                'approval_scope_key': 'executive',
                            })],
                        })
                        role_project = self.env[
                            'project.project'
                        ].sudo().create({
                            'name': '在途审批角色撤销项目',
                            'company_id': company.id,
                        })
                        role_review = role_project.with_context(
                            skip_check_state_condition=True,
                        ).request_validation()
                        first_group.write({'users': [(3, first_reviewer.id)]})
                        self._assert_review_actions_preserve_facts(
                            role_project,
                            role_review,
                            first_reviewer,
                        )
                        role_review.invalidate_recordset()
                        self.assertEqual(
                            role_review.reviewer_ids,
                            first_reviewer,
                        )
                    finally:
                        role_fixture.rollback()

            with self.subTest(eligibility_change='company_eligibility'):
                with self.env.cr.savepoint() as company_fixture:
                    try:
                        other_company = Company.create({
                            'name': '动态资格其他公司',
                        })
                        first_group.write({
                            'users': [(6, 0, [first_reviewer.id])],
                        })
                        Policy.create({
                            'name': '在途公司资格变化',
                            'code': 'init_data_04c_dynamic_company',
                            'target_model': 'project.project',
                            'company_id': company.id,
                            'approval_required': True,
                            'mode': 'single',
                            'step_ids': [(0, 0, {
                                'name': '公司资格变化步骤',
                                'approval_scope_key': 'executive',
                            })],
                        })
                        company_project = self.env[
                            'project.project'
                        ].sudo().create({
                            'name': '在途公司资格变化项目',
                            'company_id': company.id,
                        })
                        company_review = company_project.with_context(
                            skip_check_state_condition=True,
                        ).request_validation()
                        first_reviewer.write({
                            'company_id': other_company.id,
                            'company_ids': [(6, 0, [other_company.id])],
                        })
                        self._assert_review_actions_preserve_facts(
                            company_project,
                            company_review,
                            first_reviewer,
                        )
                        company_review.invalidate_recordset()
                        self.assertEqual(
                            company_review.reviewer_ids,
                            first_reviewer,
                        )
                    finally:
                        company_fixture.rollback()

            with self.subTest(eligibility_change='adjacent_step_membership'):
                with self.env.cr.savepoint() as adjacent_fixture:
                    try:
                        first_group.write({
                            'users': [(6, 0, [
                                first_reviewer.id,
                                second_reviewer.id,
                            ])],
                        })
                        second_group.write({
                            'users': [(6, 0, [
                                second_reviewer.id,
                                third_reviewer.id,
                            ])],
                        })
                        Policy.create({
                            'name': '在途相邻步骤人员变化',
                            'code': 'init_data_04c_dynamic_adjacent',
                            'target_model': 'project.project',
                            'company_id': company.id,
                            'approval_required': True,
                            'mode': 'linear',
                            'step_ids': [
                                (0, 0, {
                                    'name': '相邻第一步骤',
                                    'sequence': 10,
                                    'approval_scope_key': 'executive',
                                }),
                                (0, 0, {
                                    'name': '相邻第二步骤',
                                    'sequence': 20,
                                    'approval_scope_key': 'finance_manager',
                                }),
                            ],
                        })
                        adjacent_project = self.env[
                            'project.project'
                        ].sudo().create({
                            'name': '在途相邻步骤人员变化项目',
                            'company_id': company.id,
                        })
                        adjacent_reviews = adjacent_project.with_context(
                            skip_check_state_condition=True,
                        ).request_validation().sorted('sequence')
                        self.assertEqual(len(adjacent_reviews), 2)
                        self.assertEqual(
                            set(adjacent_reviews[0].reviewer_ids.ids),
                            {first_reviewer.id, second_reviewer.id},
                        )
                        self.assertEqual(
                            adjacent_reviews[1].reviewer_ids,
                            third_reviewer,
                        )
                        first_group.write({
                            'users': [(6, 0, [third_reviewer.id])],
                        })
                        self._assert_review_actions_preserve_facts(
                            adjacent_project,
                            adjacent_reviews[0],
                            third_reviewer,
                        )
                        adjacent_reviews.invalidate_recordset()
                        self.assertEqual(
                            set(adjacent_reviews[0].reviewer_ids.ids),
                            {first_reviewer.id, second_reviewer.id},
                        )
                        self.assertEqual(
                            adjacent_reviews[1].reviewer_ids,
                            third_reviewer,
                        )
                    finally:
                        adjacent_fixture.rollback()

            eligibility_fixture.rollback()

        for group in (
            first_group,
            second_group,
            project_manager_group,
        ):
            self.assertEqual(
                set(self.env['res.groups'].sudo().browse(
                    group.id,
                ).users.ids),
                original_users[group.id],
            )

    def _assert_approval_configuration_save_semantics(self):
        from ..handlers.approval_policy_configuration import (
            ApprovalPolicyStepsSetHandler,
        )

        Policy = self.env['sc.approval.policy'].sudo()
        Users = self.env['res.users'].sudo().with_context(
            no_reset_password=True,
        )
        executive_group = self.env.ref(
            'smart_construction_core.group_sc_cap_executive_approver'
        ).sudo()
        original_group_users = set(executive_group.users.ids)
        company = self.env.company
        base_group = self.env.ref('base.group_user')
        project_group = self.env.ref('project.group_project_user')
        contract_user_group = self.env.ref(
            'smart_construction_core.group_sc_cap_contract_user'
        )
        target_model = 'sc.contract.event'

        with self.env.cr.savepoint() as configuration_fixture:
            reviewer = Users.create({
                'name': '审批配置保存语义审核人',
                'login': 'init_data_04b_approval_save_reviewer',
                'company_id': company.id,
                'company_ids': [(6, 0, [company.id])],
                'groups_id': [(6, 0, [
                    base_group.id,
                    project_group.id,
                    executive_group.id,
                ])],
            })
            applicant = Users.create({
                'name': '审批配置保存语义普通申请人',
                'login': 'init_data_04b_approval_save_applicant',
                'company_id': company.id,
                'company_ids': [(6, 0, [company.id])],
                'groups_id': [(6, 0, [
                    base_group.id,
                    project_group.id,
                    contract_user_group.id,
                ])],
            })
            self.assertNotIn(
                executive_group,
                applicant.groups_id,
            )
            executive_group.write({
                'users': [(6, 0, [reviewer.id])],
            })
            actor_env = self.env(context={
                **self.env.context,
                'allowed_company_ids': [company.id],
                'company_id': company.id,
            })

            def apply_configuration(**params):
                return ApprovalPolicyStepsSetHandler(
                    actor_env,
                    payload={
                        'params': {
                            'model': target_model,
                            **params,
                        },
                    },
                ).handle()

            def step_payload(name, scope='executive'):
                return {
                    'name': name,
                    'approval_scope_key': scope,
                    'active': True,
                }

            with self.subTest(
                approval_configuration_case='draft_step_save',
            ):
                with self.env.cr.savepoint() as draft_fixture:
                    try:
                        policy = Policy.create({
                            'name': '审批配置草稿保存检查',
                            'code': 'init_data_04b_draft_step_save',
                            'target_model': target_model,
                            'company_id': company.id,
                            'approval_required': False,
                            'mode': 'none',
                            'active': True,
                        })
                        response = apply_configuration(
                            steps=[step_payload('草稿步骤')],
                        )
                        self.assertTrue(response['ok'])
                        policy.invalidate_recordset()
                        self.assertFalse(policy.approval_required)
                        self.assertEqual(policy.mode, 'none')
                        self.assertEqual(
                            len(policy.step_ids.filtered('active')),
                            1,
                        )
                    finally:
                        draft_fixture.rollback()

            with self.subTest(
                approval_configuration_case='save_steps_preserves_rule_state',
            ):
                with self.env.cr.savepoint() as state_fixture:
                    try:
                        policy = Policy.create({
                            'name': '启用规则步骤保存检查',
                            'code': 'init_data_04b_enabled_step_save',
                            'target_model': target_model,
                            'company_id': company.id,
                            'approval_required': True,
                            'mode': 'linear',
                            'active': True,
                            'step_ids': [
                                (0, 0, step_payload('保留步骤')),
                                (0, 0, step_payload('停用步骤')),
                            ],
                        })
                        steps = policy.step_ids.sorted('sequence')
                        response = apply_configuration(steps=[{
                            'id': steps[0].id,
                            **step_payload('保留步骤'),
                        }])
                        self.assertTrue(response['ok'])
                        policy.invalidate_recordset()
                        steps = self.env[
                            'sc.approval.step'
                        ].sudo().with_context(
                            active_test=False,
                        ).search([
                            ('policy_id', '=', policy.id),
                        ]).sorted('sequence')
                        self.assertTrue(policy.approval_required)
                        self.assertEqual(policy.mode, 'linear')
                        self.assertTrue(steps[0].active)
                        self.assertFalse(steps[1].active)
                    finally:
                        state_fixture.rollback()

            with self.subTest(
                approval_configuration_case='enabled_rule_cannot_lose_steps',
            ):
                with self.env.cr.savepoint() as invalid_fixture:
                    try:
                        policy = Policy.create({
                            'name': '启用规则不可清空检查',
                            'code': 'init_data_04b_enabled_no_steps',
                            'target_model': target_model,
                            'company_id': company.id,
                            'approval_required': True,
                            'mode': 'single',
                            'active': True,
                            'step_ids': [(0, 0, step_payload('唯一有效步骤'))],
                        })
                        step = policy.step_ids
                        with self.assertRaises(ValidationError):
                            apply_configuration(steps=[])
                        policy.invalidate_recordset()
                        step.invalidate_recordset()
                        self.assertTrue(policy.approval_required)
                        self.assertTrue(step.active)
                    finally:
                        invalid_fixture.rollback()

            with self.subTest(
                approval_configuration_case='explicit_atomic_enable',
            ):
                with self.env.cr.savepoint() as enable_fixture:
                    try:
                        policy = Policy.create({
                            'name': '显式原子启用检查',
                            'code': 'init_data_04b_atomic_enable',
                            'target_model': target_model,
                            'company_id': company.id,
                            'approval_required': False,
                            'mode': 'none',
                            'active': True,
                        })
                        response = apply_configuration(
                            approval_required=True,
                            mode='linear',
                            steps=[step_payload('原子启用步骤')],
                        )
                        self.assertTrue(response['ok'])
                        policy.invalidate_recordset()
                        self.assertTrue(policy.approval_required)
                        self.assertEqual(policy.mode, 'linear')
                        self.assertEqual(
                            len(policy.step_ids.filtered('active')),
                            1,
                        )
                    finally:
                        enable_fixture.rollback()

            with self.subTest(
                approval_configuration_case='explicit_atomic_disable',
            ):
                with self.env.cr.savepoint() as disable_fixture:
                    try:
                        policy = Policy.create({
                            'name': '显式原子关闭检查',
                            'code': 'init_data_04b_atomic_disable',
                            'target_model': target_model,
                            'company_id': company.id,
                            'approval_required': True,
                            'mode': 'linear',
                            'active': True,
                            'step_ids': [
                                (0, 0, step_payload('关闭保留一')),
                                (0, 0, step_payload('关闭保留二')),
                            ],
                        })
                        steps = policy.step_ids.sorted('sequence')
                        response = apply_configuration(
                            approval_required=False,
                            mode='none',
                            steps=[
                                {
                                    'id': step.id,
                                    **step_payload(step.name),
                                }
                                for step in steps
                            ],
                        )
                        self.assertTrue(response['ok'])
                        policy.invalidate_recordset()
                        steps = policy.step_ids.sorted('sequence')
                        self.assertFalse(policy.approval_required)
                        self.assertEqual(policy.mode, 'none')
                        self.assertEqual(
                            len(steps.filtered('active')),
                            2,
                        )
                    finally:
                        disable_fixture.rollback()

            with self.subTest(
                approval_configuration_case='enable_without_steps_is_atomic',
            ):
                with self.env.cr.savepoint() as empty_fixture:
                    try:
                        with self.assertRaises(ValidationError):
                            apply_configuration(
                                approval_required=True,
                                mode='single',
                                steps=[],
                            )
                        self.assertFalse(Policy.search([
                            ('target_model', '=', target_model),
                            ('company_id', '=', company.id),
                        ]))
                    finally:
                        empty_fixture.rollback()

            configuration_fixture.rollback()

        self.assertEqual(
            set(self.env.ref(
                'smart_construction_core.group_sc_cap_executive_approver'
            ).sudo().users.ids),
            original_group_users,
        )

    def _assert_approval_configuration_diagnostics(self):
        from ..handlers.approval_policy_configuration import (
            ApprovalPolicyStepsSetHandler,
        )

        Company = self.env['res.company'].sudo()
        Policy = self.env['sc.approval.policy'].sudo()
        Users = self.env['res.users'].sudo().with_context(
            no_reset_password=True,
        )
        Diagnostic = self.env['sc.approval.configuration.diagnostic']
        executive_group = self.env.ref(
            'smart_construction_core.group_sc_cap_executive_approver'
        ).sudo()
        finance_group = self.env.ref(
            'smart_construction_core.group_sc_cap_finance_manager'
        ).sudo()
        contract_group = self.env.ref(
            'smart_construction_core.group_sc_cap_contract_manager'
        ).sudo()
        contract_user_group = self.env.ref(
            'smart_construction_core.group_sc_cap_contract_user'
        ).sudo()
        project_manager_group = self.env.ref(
            'smart_construction_core.group_sc_cap_project_manager'
        ).sudo()
        groups = (
            executive_group,
            finance_group,
            contract_group,
            project_manager_group,
        )
        original_group_users = {
            group.id: set(group.users.ids)
            for group in groups
        }
        company = self.env.company
        base_group = self.env.ref('base.group_user')
        project_group = self.env.ref('project.group_project_user')
        target_model = 'sc.contract.event'

        def step(
            name,
            scope,
            *,
            step_id=0,
            sequence=10,
            amount_min=False,
            amount_max=False,
            active=True,
        ):
            return {
                'id': step_id,
                'name': name,
                'approval_scope_key': scope,
                'active': active,
                'amount_min': amount_min,
                'amount_max': amount_max,
                'sequence': sequence,
            }

        with self.env.cr.savepoint() as diagnostic_fixture:
            def user(label, login, user_company=company):
                return Users.create({
                    'name': label,
                    'login': login,
                    'company_id': user_company.id,
                    'company_ids': [(6, 0, [user_company.id])],
                    'groups_id': [(6, 0, [
                        base_group.id,
                        project_group.id,
                    ])],
                })

            executive_one = user(
                '审批配置诊断执行人一',
                'init_data_04b_diag_executive_one',
            )
            executive_two = user(
                '审批配置诊断执行人二',
                'init_data_04b_diag_executive_two',
            )
            finance_one = user(
                '审批配置诊断财务人',
                'init_data_04b_diag_finance_one',
            )
            contract_one = user(
                '审批配置诊断合同人',
                'init_data_04b_diag_contract_one',
            )
            project_owner_one = user(
                '审批配置诊断项目负责人一',
                'init_data_04b_diag_project_owner_one',
            )
            project_owner_two = user(
                '审批配置诊断项目负责人二',
                'init_data_04b_diag_project_owner_two',
            )
            other_company = Company.create({
                'name': '审批配置诊断其他公司',
            })
            other_company_user = user(
                '审批配置诊断其他公司人员',
                'init_data_04b_diag_other_company_user',
                other_company,
            )
            executive_group.write({
                'users': [(6, 0, [
                    executive_one.id,
                    executive_two.id,
                    other_company_user.id,
                ])],
            })
            finance_group.write({
                'users': [(6, 0, [finance_one.id])],
            })
            contract_group.write({
                'users': [(6, 0, [contract_one.id])],
            })
            project_manager_group.write({
                'users': [(6, 0, [
                    project_owner_one.id,
                    project_owner_two.id,
                ])],
            })
            actor_env = self.env(context={
                **self.env.context,
                'allowed_company_ids': [company.id],
                'company_id': company.id,
            })

            def diagnose(
                proposed_steps,
                *,
                approval_required=True,
                mode='linear',
                policy=Policy.browse(),
            ):
                return Diagnostic.diagnose(
                    policy,
                    model=target_model,
                    company=company,
                    proposed_steps=proposed_steps,
                    approval_required=approval_required,
                    mode=mode,
                )

            def issue_codes(result):
                return {
                    issue['code'] for issue in result['issues']
                }

            with self.subTest(
                approval_diagnostic_case='scope_facts_and_role_sources',
            ):
                result = diagnose([
                    step('执行组审批', 'executive'),
                ])
                self.assertEqual(len(result['scope_facts']), 17)
                executive_fact = next(
                    row for row in result['scope_facts']
                    if row['scope_key'] == 'executive'
                )
                self.assertEqual(
                    executive_fact['company_user_count'],
                    2,
                )
                self.assertEqual(
                    executive_fact['effective_user_count'],
                    2,
                )
                self.assertEqual(
                    executive_fact['resolution_mode'],
                    'company_group',
                )
                self.assertTrue(executive_fact['applicant_dependent'])
                self.assertTrue(executive_fact['available'])
                self.assertIn(
                    'executive',
                    {
                        source['role_code']
                        for source in executive_fact['role_sources']
                    },
                )
                self.assertNotIn(
                    'SINGLE_REVIEWER_APPLICANT_RISK',
                    issue_codes(result),
                )

            with self.subTest(
                approval_diagnostic_case='empty_scope_and_atomic_precheck',
            ):
                with self.env.cr.savepoint() as empty_scope_fixture:
                    try:
                        finance_group.write({'users': [(6, 0, [])]})
                        blocked = diagnose([
                            step('无财务审批人', 'finance_manager'),
                        ])
                        self.assertEqual(
                            blocked['overall_status'],
                            'blocked',
                        )
                        self.assertIn(
                            'APPROVAL_SCOPE_NO_EFFECTIVE_REVIEWERS',
                            issue_codes(blocked),
                        )
                        self.assertGreater(
                            blocked['counts']['blocking'],
                            0,
                        )
                        draft = diagnose(
                            [step('无财务审批人', 'finance_manager')],
                            approval_required=False,
                            mode='none',
                        )
                        self.assertIn(
                            'APPROVAL_SCOPE_NO_EFFECTIVE_REVIEWERS',
                            issue_codes(draft),
                        )
                        self.assertEqual(draft['counts']['blocking'], 0)
                        self.assertFalse(
                            any(issue['blocking'] for issue in draft['issues'])
                        )

                        handler_payload = {
                            'model': target_model,
                            'approval_required': True,
                            'mode': 'single',
                            'steps': [step(
                                '启用时无审批人',
                                'finance_manager',
                            )],
                        }
                        with self.assertRaisesRegex(
                            ValidationError,
                            '没有有效审批人员',
                        ):
                            ApprovalPolicyStepsSetHandler(
                                actor_env,
                                payload={'params': handler_payload},
                            ).handle()
                        self.assertFalse(Policy.search([
                            ('target_model', '=', target_model),
                            ('company_id', '=', company.id),
                        ]))

                        draft_response = ApprovalPolicyStepsSetHandler(
                            actor_env,
                            payload={
                                'params': {
                                    **handler_payload,
                                    'approval_required': False,
                                    'mode': 'none',
                                },
                            },
                        ).handle()
                        self.assertTrue(draft_response['ok'])
                        self.assertFalse(
                            draft_response['data']['policy'][
                                'approval_required'
                            ]
                        )
                        response_diagnostics = draft_response['data'][
                            'diagnostics'
                        ]
                        self.assertIn(
                            'APPROVAL_SCOPE_NO_EFFECTIVE_REVIEWERS',
                            issue_codes(response_diagnostics),
                        )
                        self.assertEqual(
                            response_diagnostics['counts']['blocking'],
                            0,
                        )
                    finally:
                        empty_scope_fixture.rollback()

            with self.subTest(
                approval_diagnostic_case='project_owner_dynamic',
            ):
                result = diagnose([
                    step('项目负责人审批', 'project_manager'),
                ], mode='single')
                fact = next(
                    row for row in result['scope_facts']
                    if row['scope_key'] == 'project_manager'
                )
                self.assertEqual(
                    fact['resolution_mode'],
                    'project_owner_runtime',
                )
                self.assertIsNone(fact['effective_user_count'])
                self.assertEqual(fact['qualified_pool_count'], 2)
                self.assertIn(
                    'PROJECT_OWNER_DYNAMIC',
                    issue_codes(result),
                )
                self.assertEqual(result['counts']['blocking'], 0)

            with self.subTest(
                approval_diagnostic_case='single_reviewer_applicant_risk',
            ):
                with self.env.cr.savepoint() as single_fixture:
                    try:
                        executive_group.write({
                            'users': [(6, 0, [executive_one.id])],
                        })
                        result = diagnose([
                            step('单审批人步骤', 'executive'),
                        ])
                        self.assertIn(
                            'SINGLE_REVIEWER_APPLICANT_RISK',
                            issue_codes(result),
                        )
                        self.assertNotIn(
                            'ADJACENT_REVIEWER_EXHAUSTED',
                            issue_codes(result),
                        )
                        self.assertNotIn(
                            'ADJACENT_REVIEWER_RUNTIME_DEPENDENT',
                            issue_codes(result),
                        )
                        self.assertNotIn(
                            'APPLICANT_REVIEWER_EXHAUSTED',
                            issue_codes(result),
                        )
                        self.assertEqual(result['counts']['blocking'], 0)
                    finally:
                        single_fixture.rollback()

            with self.subTest(
                approval_diagnostic_case='adjacent_reviewer_requirement',
            ):
                with self.env.cr.savepoint() as adjacent_fixture:
                    try:
                        executive_group.write({
                            'users': [(6, 0, [executive_one.id])],
                        })
                        finance_group.write({
                            'users': [(6, 0, [executive_one.id])],
                        })
                        exhausted = diagnose([
                            step('第一层', 'executive', sequence=10),
                            step(
                                '第二层',
                                'finance_manager',
                                sequence=20,
                            ),
                        ])
                        self.assertIn(
                            'ADJACENT_REVIEWER_EXHAUSTED',
                            issue_codes(exhausted),
                        )
                        self.assertGreater(
                            exhausted['counts']['blocking'],
                            0,
                        )
                    finally:
                        adjacent_fixture.rollback()

                with self.env.cr.savepoint() as coalesced_fixture:
                    try:
                        executive_group.write({
                            'users': [(6, 0, [
                                executive_one.id,
                                executive_two.id,
                            ])],
                        })
                        coalesced = diagnose([
                            step('连续一', 'executive', sequence=10),
                            step('连续二', 'executive', sequence=20),
                        ])
                        self.assertNotIn(
                            'ADJACENT_REVIEWER_EXHAUSTED',
                            issue_codes(coalesced),
                        )
                        self.assertTrue(coalesced['coverage'])
                        self.assertTrue(all(
                            len(row['matched_levels']) == 1
                            for row in coalesced['coverage']
                        ))
                    finally:
                        coalesced_fixture.rollback()

            with self.subTest(
                approval_diagnostic_case=(
                    'dynamic_project_owner_adjacent_chain'
                ),
            ):
                with self.env.cr.savepoint() as dynamic_fixture:
                    try:
                        project_manager_group.write({
                            'users': [(6, 0, [
                                project_owner_one.id,
                                project_owner_two.id,
                            ])],
                        })
                        finance_group.write({
                            'users': [(6, 0, [
                                project_owner_two.id,
                            ])],
                        })
                        result = diagnose([
                            step(
                                '项目负责人审批',
                                'project_manager',
                                sequence=10,
                            ),
                            step(
                                '财务负责人审批',
                                'finance_manager',
                                sequence=20,
                            ),
                        ])
                        self.assertNotIn(
                            'ADJACENT_REVIEWER_EXHAUSTED',
                            issue_codes(result),
                        )
                        self.assertIn(
                            'ADJACENT_REVIEWER_RUNTIME_DEPENDENT',
                            issue_codes(result),
                        )
                        self.assertEqual(result['counts']['blocking'], 0)

                        policy = Policy.create({
                            'name': '动态项目负责人连续审批对账',
                            'code': (
                                'init_data_04b_dynamic_adjacent_runtime'
                            ),
                            'target_model': 'project.project',
                            'company_id': company.id,
                            'approval_required': True,
                            'mode': 'linear',
                            'step_ids': [
                                (0, 0, step(
                                    '项目负责人审批',
                                    'project_manager',
                                    sequence=10,
                                )),
                                (0, 0, step(
                                    '财务负责人审批',
                                    'finance_manager',
                                    sequence=20,
                                )),
                            ],
                        })
                        self.assertTrue(policy)
                        working_project = self.env[
                            'project.project'
                        ].sudo().create({
                            'name': '动态连续审批可办理项目',
                            'company_id': company.id,
                            'user_id': project_owner_one.id,
                        })
                        working_reviews = working_project.with_context(
                            skip_check_state_condition=True,
                        ).request_validation().sorted('sequence')
                        self.assertEqual(len(working_reviews), 2)
                        self.assertEqual(
                            working_reviews[0].reviewer_ids.ids,
                            [project_owner_one.id],
                        )
                        self.assertEqual(
                            working_reviews[1].reviewer_ids.ids,
                            [project_owner_two.id],
                        )

                        blocked_project = self.env[
                            'project.project'
                        ].sudo().create({
                            'name': '动态连续审批耗尽项目',
                            'company_id': company.id,
                            'user_id': project_owner_two.id,
                        })
                        with self.assertRaisesRegex(
                            UserError,
                            '没有不同于上一步的审批人',
                        ):
                            blocked_project.with_context(
                                skip_check_state_condition=True,
                            ).request_validation()
                        self.assertFalse(blocked_project.review_ids)

                        project_manager_group.write({
                            'users': [(6, 0, [
                                project_owner_two.id,
                            ])],
                        })
                        deterministic = diagnose([
                            step(
                                '单负责人审批',
                                'project_manager',
                                sequence=10,
                            ),
                            step(
                                '同一财务审批',
                                'finance_manager',
                                sequence=20,
                            ),
                        ])
                        self.assertIn(
                            'ADJACENT_REVIEWER_EXHAUSTED',
                            issue_codes(deterministic),
                        )
                        self.assertGreater(
                            deterministic['counts']['blocking'],
                            0,
                        )
                    finally:
                        dynamic_fixture.rollback()

            with self.subTest(
                approval_diagnostic_case=(
                    'no_possible_applicant_context_is_not_safe'
                ),
            ):
                def scoped_company(label, login_prefix, names):
                    probe_company = Company.create({"name": label})
                    members = {}
                    for name in names:
                        members[name] = Users.create({
                            "name": "%s %s" % (label, name),
                            "login": "%s_%s" % (login_prefix, name.lower()),
                            "company_id": probe_company.id,
                            "company_ids": [(6, 0, [probe_company.id])],
                            "groups_id": [(6, 0, [base_group.id])],
                        })
                    return probe_company, members

                with self.env.cr.savepoint() as strict_ab_fixture:
                    try:
                        probe_company, members = scoped_company(
                            "审批诊断 A/B 公司",
                            "init_data_04br2_ab",
                            ("A", "B"),
                        )
                        project_manager_group.write({
                            "users": [(6, 0, [
                                members["A"].id,
                                members["B"].id,
                            ])],
                        })
                        finance_group.write({
                            "users": [(6, 0, [members["B"].id])],
                        })
                        result = Diagnostic.diagnose(
                            Policy.browse(),
                            model=target_model,
                            company=probe_company,
                            proposed_steps=[
                                step(
                                    "A/B 项目负责人",
                                    "project_manager",
                                    sequence=10,
                                ),
                                step(
                                    "仅 B 财务",
                                    "finance_manager",
                                    sequence=20,
                                ),
                            ],
                            approval_required=True,
                            mode="linear",
                        )
                        self.assertIn(
                            "APPLICANT_REVIEWER_EXHAUSTED",
                            issue_codes(result),
                        )
                        self.assertGreater(
                            result["counts"]["blocking"],
                            0,
                        )
                    finally:
                        strict_ab_fixture.rollback()

                with self.env.cr.savepoint() as applicant_only_fixture:
                    try:
                        probe_company, members = scoped_company(
                            "审批诊断 A/B/C 公司",
                            "init_data_04br2_abc",
                            ("A", "B", "C"),
                        )
                        executive_group.write({
                            "users": [(6, 0, [members["A"].id])],
                        })
                        finance_group.write({
                            "users": [(6, 0, [members["B"].id])],
                        })
                        contract_group.write({
                            "users": [(6, 0, [members["C"].id])],
                        })
                        contract_user_group.write({
                            "users": [(6, 0, [members["A"].id])],
                        })
                        members["B"].write({
                            "groups_id": [(4, contract_user_group.id)],
                        })
                        members["C"].write({
                            "groups_id": [(4, contract_user_group.id)],
                        })
                        result = Diagnostic.diagnose(
                            Policy.browse(),
                            model=target_model,
                            company=probe_company,
                            proposed_steps=[
                                step("A", "executive", sequence=10),
                                step("B", "finance_manager", sequence=20),
                                step("C", "contract_manager", sequence=30),
                            ],
                            approval_required=True,
                            mode="linear",
                        )
                        self.assertIn(
                            "APPLICANT_REVIEWER_EXHAUSTED",
                            issue_codes(result),
                        )
                        self.assertGreater(
                            result["counts"]["blocking"],
                            0,
                        )
                    finally:
                        applicant_only_fixture.rollback()

                with self.env.cr.savepoint() as mixed_applicant_fixture:
                    try:
                        probe_company, members = scoped_company(
                            "审批诊断 A/B/C/D 公司",
                            "init_data_04br2_abcd",
                            ("A", "B", "C", "D"),
                        )
                        executive_group.write({
                            "users": [(6, 0, [members["A"].id])],
                        })
                        finance_group.write({
                            "users": [(6, 0, [members["B"].id])],
                        })
                        contract_group.write({
                            "users": [(6, 0, [members["C"].id])],
                        })
                        contract_user_group.write({
                            "users": [(6, 0, [
                                members["A"].id,
                                members["B"].id,
                                members["C"].id,
                                members["D"].id,
                            ])],
                        })
                        result = Diagnostic.diagnose(
                            Policy.browse(),
                            model=target_model,
                            company=probe_company,
                            proposed_steps=[
                                step("A", "executive", sequence=10),
                                step("B", "finance_manager", sequence=20),
                                step("C", "contract_manager", sequence=30),
                            ],
                            approval_required=True,
                            mode="linear",
                        )
                        self.assertNotIn(
                            "ADJACENT_REVIEWER_EXHAUSTED",
                            issue_codes(result),
                        )
                        self.assertIn(
                            "ADJACENT_REVIEWER_RUNTIME_DEPENDENT",
                            issue_codes(result),
                        )
                        self.assertEqual(result["counts"]["blocking"], 0)
                    finally:
                        mixed_applicant_fixture.rollback()

                for applicant_case in (
                    "external_share",
                    "internal_without_model_access",
                ):
                    with self.env.cr.savepoint() as excluded_fixture:
                        try:
                            probe_company, members = scoped_company(
                                "审批诊断无申请资格 %s" % applicant_case,
                                "init_data_04d05_%s" % applicant_case,
                                ("A", "B", "C", "D"),
                            )
                            executive_group.write({
                                "users": [(6, 0, [members["A"].id])],
                            })
                            finance_group.write({
                                "users": [(6, 0, [members["B"].id])],
                            })
                            contract_group.write({
                                "users": [(6, 0, [members["C"].id])],
                            })
                            contract_user_group.write({
                                "users": [(6, 0, [
                                    members["A"].id,
                                    members["B"].id,
                                    members["C"].id,
                                ])],
                            })
                            if applicant_case == "external_share":
                                members["D"].write({
                                    "groups_id": [(6, 0, [
                                        self.env.ref(
                                            "base.group_portal"
                                        ).id,
                                    ])],
                                })
                                self.assertTrue(members["D"].share)
                            result = Diagnostic.diagnose(
                                Policy.browse(),
                                model=target_model,
                                company=probe_company,
                                proposed_steps=[
                                    step("A", "executive", sequence=10),
                                    step(
                                        "B",
                                        "finance_manager",
                                        sequence=20,
                                    ),
                                    step(
                                        "C",
                                        "contract_manager",
                                        sequence=30,
                                    ),
                                ],
                                approval_required=True,
                                mode="linear",
                            )
                            self.assertIn(
                                "APPLICANT_REVIEWER_EXHAUSTED",
                                issue_codes(result),
                            )
                            self.assertGreater(
                                result["counts"]["blocking"],
                                0,
                            )
                        finally:
                            excluded_fixture.rollback()

                with self.env.cr.savepoint() as acl_error_fixture:
                    try:
                        probe_company, members = scoped_company(
                            "审批诊断 ACL 探测异常公司",
                            "init_data_04d06_acl_error",
                            ("A", "B"),
                        )
                        executive_group.write({
                            "users": [(6, 0, [members["A"].id])],
                        })
                        contract_user_group.write({
                            "users": [(6, 0, [members["A"].id])],
                        })
                        target_class = type(self.env[target_model])
                        original_check_access_rights = (
                            target_class.check_access_rights
                        )

                        def acl_probe(
                            records,
                            operation,
                            raise_exception=False,
                        ):
                            if (
                                operation == "read"
                                and records.env.uid == members["B"].id
                            ):
                                raise RuntimeError(
                                    "synthetic ACL probe failure"
                                )
                            return original_check_access_rights(
                                records,
                                operation,
                                raise_exception=raise_exception,
                            )

                        with patch.object(
                            target_class,
                            "check_access_rights",
                            new=acl_probe,
                        ):
                            applicant_scope = (
                                Diagnostic._company_applicant_scope(
                                    probe_company,
                                    target_model,
                                )
                            )
                            self.assertIn(
                                members["A"],
                                applicant_scope["eligible"],
                            )
                            self.assertNotIn(
                                members["B"],
                                applicant_scope["eligible"],
                            )
                            self.assertIn(
                                members["B"],
                                applicant_scope["unknown"],
                            )
                            result = Diagnostic.diagnose(
                                Policy.browse(),
                                model=target_model,
                                company=probe_company,
                                proposed_steps=[
                                    step(
                                        "ACL 异常单步骤",
                                        "executive",
                                        sequence=10,
                                    ),
                                ],
                                approval_required=True,
                                mode="single",
                            )
                        self.assertIn(
                            "SINGLE_REVIEWER_APPLICANT_RISK",
                            issue_codes(result),
                        )
                        self.assertNotIn(
                            "APPLICANT_REVIEWER_EXHAUSTED",
                            issue_codes(result),
                        )
                        self.assertEqual(result["counts"]["blocking"], 0)
                    finally:
                        acl_error_fixture.rollback()

            with self.subTest(
                approval_diagnostic_case='amount_overlap_and_gap',
            ):
                with self.env.cr.savepoint() as amount_fixture:
                    try:
                        amount_applicant = Users.create({
                            'name': '审批诊断金额链外申请人',
                            'login': (
                                'init_data_04d05_amount_outside_applicant'
                            ),
                            'company_id': company.id,
                            'company_ids': [(6, 0, [company.id])],
                            'groups_id': [(6, 0, [
                                base_group.id,
                                contract_user_group.id,
                            ])],
                        })
                        self.assertIn(
                            contract_user_group,
                            amount_applicant.groups_id,
                        )
                        executive_group.write({
                            'users': [(6, 0, [
                                executive_one.id,
                                executive_two.id,
                            ])],
                        })
                        overlap = diagnose([
                            step('基础审批', 'executive', sequence=10),
                            step(
                                '财务金额审批',
                                'finance_manager',
                                sequence=20,
                                amount_min=100.0,
                            ),
                            step(
                                '合同金额审批',
                                'contract_manager',
                                sequence=30,
                                amount_min=500.0,
                            ),
                        ])
                        self.assertIn(
                            'AMOUNT_RANGE_OVERLAP',
                            issue_codes(overlap),
                        )
                        self.assertNotIn(
                            'AMOUNT_COVERAGE_GAP',
                            issue_codes(overlap),
                        )
                        self.assertEqual(
                            overlap['counts']['blocking'],
                            0,
                        )
                        self.assertTrue(any(
                            row['conditioned_overlap']
                            and len(row['matched_levels']) == 3
                            for row in overlap['coverage']
                        ))

                        gap = diagnose([
                            step(
                                '仅覆盖一百以内',
                                'executive',
                                amount_max=100.0,
                            ),
                        ])
                        self.assertIn(
                            'AMOUNT_COVERAGE_GAP',
                            issue_codes(gap),
                        )
                        self.assertGreater(gap['counts']['blocking'], 0)
                    finally:
                        amount_fixture.rollback()

            with self.subTest(
                approval_diagnostic_case='in_flight_impact',
            ):
                with self.env.cr.savepoint() as flight_fixture:
                    try:
                        executive_group.write({
                            'users': [(6, 0, [
                                executive_one.id,
                                executive_two.id,
                            ])],
                        })
                        policy = Policy.create({
                            'name': '在途影响诊断规则',
                            'code': 'init_data_04b_inflight_diagnostic',
                            'target_model': target_model,
                            'company_id': company.id,
                            'approval_required': True,
                            'mode': 'single',
                            'step_ids': [(0, 0, step(
                                '在途步骤',
                                'executive',
                            ))],
                        })
                        project = self.env[
                            'project.project'
                        ].sudo().create({
                            'name': '审批配置诊断项目',
                            'company_id': company.id,
                        })
                        event = self.env[
                            'sc.contract.event'
                        ].sudo().create({
                            'name': '审批配置诊断事件',
                            'event_type': 'design_change',
                            'project_id': project.id,
                            'amount_impact': 50.0,
                        })
                        review = event.with_context(
                            skip_check_state_condition=True,
                        ).request_validation()
                        self.assertTrue(review)
                        result = Diagnostic.diagnose(
                            policy,
                            model=target_model,
                            company=company,
                        )
                        self.assertGreaterEqual(
                            result['in_flight']['review_count'],
                            1,
                        )
                        self.assertEqual(
                            result['in_flight']['preserved_count'],
                            result['in_flight']['review_count'],
                        )
                        self.assertIn(
                            review.id,
                            {
                                row['id']
                                for row in result['in_flight']['records']
                            },
                        )
                        self.assertIn(
                            'IN_FLIGHT_REVIEWS_PRESERVED',
                            issue_codes(result),
                        )
                    finally:
                        flight_fixture.rollback()

            diagnostic_fixture.rollback()

        for group in groups:
            self.assertEqual(
                set(self.env['res.groups'].sudo().browse(
                    group.id,
                ).users.ids),
                original_group_users[group.id],
            )

    def _assert_consecutive_reviewers_are_distinct(self):
        Users = self.env['res.users'].sudo().with_context(no_reset_password=True)
        Policy = self.env['sc.approval.policy'].sudo()
        first_group = self.env.ref(
            'smart_construction_core.group_sc_cap_executive_approver'
        ).sudo()
        second_group = self.env.ref(
            'smart_construction_core.group_sc_cap_finance_manager'
        ).sudo()
        original_users = {
            first_group.id: set(first_group.users.ids),
            second_group.id: set(second_group.users.ids),
        }
        base_group = self.env.ref('base.group_user')
        project_group = self.env.ref('project.group_project_user')
        company = self.env.company
        policy_code = 'init_data_04c_distinct_reviewer_probe'
        user_ids = []
        with self.env.cr.savepoint() as dedupe_fixture:
            first_group.write({'users': [(6, 0, [])]})
            second_group.write({'users': [(6, 0, [])]})
            shared = Users.create({
                'name': '连续共享审批人',
                'login': 'init_data_04c_shared_chain_reviewer',
                'company_id': company.id,
                'company_ids': [(6, 0, [company.id])],
                'groups_id': [(6, 0, [
                    base_group.id,
                    project_group.id,
                    first_group.id,
                    second_group.id,
                ])],
            })
            first_only = Users.create({
                'name': '第一层专属审批人',
                'login': 'init_data_04c_first_chain_reviewer',
                'company_id': company.id,
                'company_ids': [(6, 0, [company.id])],
                'groups_id': [(6, 0, [
                    base_group.id,
                    project_group.id,
                    first_group.id,
                ])],
            })
            second_only = Users.create({
                'name': '第二层专属审批人',
                'login': 'init_data_04c_second_chain_reviewer',
                'company_id': company.id,
                'company_ids': [(6, 0, [company.id])],
                'groups_id': [(6, 0, [
                    base_group.id,
                    project_group.id,
                    second_group.id,
                ])],
            })
            user_ids = [shared.id, first_only.id, second_only.id]
            Policy.create({
                'name': '连续步骤审批人去重',
                'code': policy_code,
                'target_model': 'project.project',
                'company_id': company.id,
                'approval_required': True,
                'mode': 'linear',
                'step_ids': [
                    (0, 0, {
                        'name': '第一层审核',
                        'sequence': 10,
                        'approval_scope_key': 'executive',
                    }),
                    (0, 0, {
                        'name': '第二层审核',
                        'sequence': 20,
                        'approval_scope_key': 'finance_manager',
                    }),
                ],
            })
            project = self.env['project.project'].sudo().create({
                'name': '连续审批人去重项目',
                'company_id': company.id,
            })
            reviews = project.request_validation().sorted('sequence')
            self.assertEqual(len(reviews), 2)
            self.assertEqual(reviews[0].reviewer_ids, shared | first_only)
            self.assertEqual(reviews[1].reviewer_ids, second_only)
            self.assertFalse(reviews[0].reviewer_ids & reviews[1].reviewer_ids)

            second_group.write({'users': [(3, second_only.id)]})
            exhausted_project = self.env['project.project'].sudo().create({
                'name': '连续审批人耗尽项目',
                'company_id': company.id,
            })
            with self.assertRaisesRegex(UserError, '没有不同于上一步的审批人'):
                exhausted_project.request_validation()
            self.assertFalse(exhausted_project.review_ids)
            dedupe_fixture.rollback()

        self.assertFalse(Policy.search([('code', '=', policy_code)]))
        self.assertFalse(Users.search_count([('id', 'in', user_ids)]))
        self.assertEqual(
            set(self.env.ref(
                'smart_construction_core.group_sc_cap_executive_approver'
            ).sudo().users.ids),
            original_users[first_group.id],
        )
        self.assertEqual(
            set(self.env.ref(
                'smart_construction_core.group_sc_cap_finance_manager'
            ).sudo().users.ids),
            original_users[second_group.id],
        )

    def _assert_unified_variation_approval_coverage(self):
        Policy = self.env['sc.approval.policy'].sudo()
        group = self.env.ref(
            'smart_construction_core.group_sc_cap_executive_approver'
        ).sudo()
        original_group_users = set(group.users.ids)
        admin = self.env.ref('base.user_admin').sudo()
        company = self.env.company
        codes = [
            'init_data_04c_site_variation_coverage',
            'init_data_04c_contract_change_coverage',
        ]
        self.assertFalse(Policy.search([
            ('target_model', 'in', ['sc.site.variation', 'sc.contract.change']),
        ]))
        with self.env.cr.savepoint() as approval_coverage_fixture:
            group.write({'users': [(6, 0, [admin.id])]})
            for code, target_model, label in [
                (codes[0], 'sc.site.variation', '工程签证审批'),
                (codes[1], 'sc.contract.change', '合同变更审批'),
            ]:
                Policy.create({
                    'name': label,
                    'code': code,
                    'target_model': target_model,
                    'company_id': company.id,
                    'approval_required': True,
                    'mode': 'single',
                    'step_ids': [(0, 0, {
                        'name': label + '步骤',
                        'approval_scope_key': 'executive',
                    })],
                })

            project = self.env['project.project'].sudo().create({
                'name': '统一审批覆盖项目',
                'company_id': company.id,
            })
            partner = self.env['res.partner'].sudo().create({
                'name': '统一审批覆盖相对方',
            })
            contract = self.env['construction.contract'].sudo().create({
                'subject': '统一审批覆盖合同',
                'type': 'in',
                'project_id': project.id,
                'partner_id': partner.id,
                'amount_final': 1000,
            })
            variation = self.env['sc.site.variation'].sudo().create({
                'project_id': project.id,
                'contract_id': contract.id,
                'subject': '统一审批现场签证',
                'estimated_amount_delta': 120,
            })
            self.assertFalse(variation.review_ids)
            variation.action_submit()
            self.assertEqual(variation.state, 'submitted')
            self.assertTrue(variation.review_ids)
            variation.with_user(admin).action_confirm()
            self.assertEqual(variation.state, 'confirmed')
            self.assertEqual(variation.sc_change_revision, 1)

            change = self.env['sc.contract.change'].sudo().create({
                'contract_id': contract.id,
                'subject': '统一审批合同变更',
                'amount_delta': 120,
            })
            self.assertFalse(change.review_ids)
            change.action_submit()
            self.assertEqual(change.state, 'submitted')
            self.assertTrue(change.review_ids)
            change.with_user(admin).action_effective()
            self.assertEqual(change.state, 'effective')
            approval_coverage_fixture.rollback()

        self.assertFalse(Policy.search([('code', 'in', codes)]))
        self.assertEqual(
            set(self.env.ref(
                'smart_construction_core.group_sc_cap_executive_approver'
            ).sudo().users.ids),
            original_group_users,
        )

    def _assert_default_disabled_submission_flows(self):
        flow_savepoint = self.env.cr.savepoint()
        company = self.env[
            'sc.tenant.company.registration'
        ].sudo()._create_non_customer_space(
            tenant_key='approval-default-disabled-flows',
            purpose='test',
            company_name='Approval default disabled flows',
        ).company_id
        base_group = self.env.ref('base.group_user')
        native_project_group = self.env.ref('project.group_project_user')
        non_customer_data_group = self.env.ref(
            'smart_core.group_smart_core_non_customer_data_user'
        )
        material_group = self.env.ref(
            'smart_construction_core.group_sc_cap_material_user'
        )
        finance_user_group = self.env.ref(
            'smart_construction_core.group_sc_cap_finance_user'
        )
        Users = self.env['res.users'].sudo().with_context(
            no_reset_password=True
        )
        material_actor = Users.create({
            'name': 'Approval default material actor',
            'login': 'approval.default.material.actor',
            'company_id': company.id,
            'company_ids': [(6, 0, company.ids)],
            'groups_id': [(6, 0, (
                base_group
                | native_project_group
                | non_customer_data_group
                | material_group
            ).ids)],
        })
        payment_actor = Users.create({
            'name': 'Approval default payment actor',
            'login': 'approval.default.payment.actor',
            'company_id': company.id,
            'company_ids': [(6, 0, company.ids)],
            'groups_id': [(6, 0, (
                base_group
                | non_customer_data_group
                | finance_user_group
            ).ids)],
        })

        with self.env.cr.savepoint() as submission_fixture:
            approval_policy = self.env['sc.approval.policy'].sudo()
            material_policy = self.env.ref(
                'smart_construction_core.approval_policy_material_plan'
            ).sudo()
            payment_policy = self.env.ref(
                'smart_construction_core.approval_policy_payment_request'
            ).sudo()
            original_material_company = material_policy.company_id
            original_payment_company = payment_policy.company_id
            material_policy.write({'company_id': company.id})
            payment_policy.write({'company_id': company.id})

            for model_name, policy, step_xmlid, scope_key in (
                (
                    'project.material.plan',
                    material_policy,
                    'smart_construction_core.approval_step_material_plan_10',
                    'material_manager',
                ),
                (
                    'payment.request',
                    payment_policy,
                    'smart_construction_core.approval_step_payment_request_10',
                    'finance_manager',
                ),
            ):
                resolved = approval_policy.get_active_policy(
                    model_name,
                    company=company,
                )
                self.assertEqual(resolved, policy)
                self.assertEqual(resolved.company_id, company)
                self.assertFalse(resolved.approval_required)
                self.assertEqual(resolved.mode, 'none')
                self.assertEqual(len(resolved.step_ids), 1)
                self.assertEqual(
                    resolved.step_ids,
                    self.env.ref(step_xmlid).sudo(),
                )
                self.assertEqual(
                    resolved.step_ids.approval_scope_key,
                    scope_key,
                )
                self.assertFalse(approval_policy.is_approval_required(
                    model_name,
                    company=company,
                ))
            material_project = self.env['project.project'].sudo().with_company(
                company
            ).create({
                'name': 'Approval default material project',
                'company_id': company.id,
                'user_id': material_actor.id,
            })
            material_project.message_subscribe(
                partner_ids=[material_actor.partner_id.id]
            )
            unit = self.env.ref('uom.product_uom_unit')
            MaterialCatalog = self.env['sc.material.catalog'].sudo()
            material = MaterialCatalog.with_company(company).create({
                'code': 'APPROVAL-DEFAULT-MATERIAL',
                'name': '默认审批关闭材料',
                'company_id': company.id,
                'spec_model': 'DEFAULT-SPEC',
                'uom_id': unit.id,
            })
            Plan = self.env['project.material.plan'].sudo()
            invalid_plan = Plan.with_company(company).create({
                'project_id': material_project.id,
            })
            with self.assertRaises(UserError), self.cr.savepoint():
                invalid_plan.with_user(
                    material_actor
                ).with_company(company).with_context(
                    allowed_company_ids=company.ids
                ).action_submit()
            self.assertEqual(invalid_plan.state, 'draft')
            self.assertFalse(invalid_plan.review_ids)

            valid_plan = Plan.with_company(company).create({
                'project_id': material_project.id,
                'line_ids': [(0, 0, {
                    'material_catalog_id': material.id,
                    'quantity': 1.0,
                })],
            })
            valid_plan.with_user(
                material_actor
            ).with_company(company).with_context(
                allowed_company_ids=company.ids
            ).action_submit()
            valid_plan.invalidate_recordset()
            self.assertEqual(valid_plan.state, 'approved')
            self.assertEqual(valid_plan.validation_status, 'no')
            self.assertFalse(valid_plan.review_ids)

            payment_project = self.env['project.project'].sudo().with_company(
                company
            ).create({
                'name': 'Approval default payment project',
                'company_id': company.id,
                'funding_enabled': True,
                'user_id': payment_actor.id,
            })
            payment_project.message_subscribe(
                partner_ids=[payment_actor.partner_id.id]
            )
            partner = self.env['res.partner'].sudo().create({
                'name': 'Approval default payment partner',
            })
            Payment = self.env['payment.request'].sudo()
            invalid_payment = Payment.with_company(company).create({
                'name': 'APPROVAL-DEFAULT-PAYMENT-INVALID',
                'type': 'pay',
                'project_id': payment_project.id,
                'partner_id': partner.id,
                'amount': 100.0,
                'state': 'draft',
            })
            with self.assertRaises(UserError), self.cr.savepoint():
                invalid_payment.with_user(
                    payment_actor
                ).with_company(company).with_context(
                    allowed_company_ids=company.ids
                ).action_submit()
            self.assertEqual(invalid_payment.state, 'draft')
            self.assertFalse(invalid_payment.review_ids)

            contract = self.env['construction.contract'].sudo().with_company(
                company
            ).create({
                'subject': 'Approval default payment basis',
                'type': 'in',
                'project_id': payment_project.id,
                'partner_id': partner.id,
            })
            payment = Payment.with_company(company).create({
                'name': 'APPROVAL-DEFAULT-PAYMENT-VALID',
                'type': 'pay',
                'project_id': payment_project.id,
                'partner_id': partner.id,
                'contract_id': contract.id,
                'amount': 100.0,
                'state': 'draft',
            })
            self.env['payment.request.line'].sudo().with_company(
                company
            ).create({
                'request_id': payment.id,
                'legacy_line_id': 'APPROVAL-DEFAULT-PAYMENT-LINE',
                'legacy_parent_id': 'APPROVAL-DEFAULT-PAYMENT-PARENT',
                'contract_id': contract.id,
                'amount': payment.amount,
                'current_pay_amount': payment.amount,
            })
            baseline = self.env['project.funding.baseline'].sudo().with_company(
                company
            ).create({
                'project_id': payment_project.id,
                'total_amount': 1000.0,
                'period_start': '2026-01-01',
                'period_end': '2026-12-31',
                'line_ids': [(0, 0, {
                    'name': 'Approval default funding plan',
                    'planned_amount': 1000.0,
                })],
            })
            baseline.action_activate()
            with self.assertRaises(AccessError):
                payment.with_user(payment_actor).read(['amount'])
            zero_payment = Payment.with_company(company).create({
                'name': 'APPROVAL-DEFAULT-PAYMENT-ZERO',
                'type': 'pay',
                'project_id': payment_project.id,
                'partner_id': partner.id,
                'contract_id': contract.id,
                'amount': 0.0,
                'state': 'draft',
            })
            with self.assertRaises(UserError) as zero_amount_blocked:
                zero_payment.with_user(
                    payment_actor
                ).with_company(company).with_context(
                    allowed_company_ids=company.ids
                ).action_submit()
            self.assertNotIsInstance(
                zero_amount_blocked.exception,
                AccessError,
            )
            self.assertIn(
                '申请金额必须大于 0。',
                str(zero_amount_blocked.exception),
            )
            self.assertEqual(zero_payment.state, 'draft')
            over_cap_payment = Payment.with_company(company).create({
                'name': 'APPROVAL-DEFAULT-PAYMENT-OVER-CAP',
                'type': 'pay',
                'project_id': payment_project.id,
                'partner_id': partner.id,
                'contract_id': contract.id,
                'amount': 1200.0,
                'state': 'draft',
            })
            funding_advisory = next(
                row
                for row in over_cap_payment.with_user(
                    payment_actor
                ).with_company(company).with_context(
                    allowed_company_ids=company.ids
                )._collect_payment_advisories('submit')
                if row['reason_code'] == 'P0_PAYMENT_FUNDING_CAP_EXCEEDED'
            )
            redacted_funding_message = (
                '本次申请将超过项目资金基准上限，'
                '请核对申请金额或项目资金安排。'
            )
            self.assertIn(
                redacted_funding_message,
                funding_advisory['message'],
            )
            self.assertEqual(
                funding_advisory['reasons'],
                [redacted_funding_message],
            )
            funding_feedback = json.dumps(
                funding_advisory,
                ensure_ascii=False,
            )
            self.assertNotIn('1,200', funding_feedback)
            self.assertNotIn('1200', funding_feedback)
            self.assertNotIn('1,000', funding_feedback)
            self.assertNotIn('1000', funding_feedback)
            payment.with_user(
                payment_actor
            ).with_company(company).with_context(
                allowed_company_ids=company.ids
            ).action_submit()
            payment.invalidate_recordset()
            self.assertEqual(payment.state, 'approved')
            self.assertEqual(payment.validation_status, 'no')
            self.assertFalse(payment.review_ids)
            self.assertFalse(self.env['sc.payment.execution'].sudo().search_count([
                ('payment_request_id', '=', payment.id),
            ]))
            self.assertEqual(
                self.env['tier.review'].sudo().search_count([]),
                0,
            )
            submission_fixture.rollback()
        flow_savepoint.rollback()
        material_policy.invalidate_recordset()
        payment_policy.invalidate_recordset()
        self.assertEqual(material_policy.company_id, original_material_company)
        self.assertEqual(payment_policy.company_id, original_payment_company)

    def _assert_purchase_manager_procurement_scene_reachability(
        self,
        purchase_manager,
        company,
    ):
        from odoo.addons.smart_core.delivery.scene_identity import (
            native_delegate_scene_key,
        )

        with self.env.cr.savepoint() as scene_fixture:
            self._ensure_published_scenario_fixture()
            visible_menu_ids = self.env['ir.ui.menu'].with_user(
                purchase_manager
            ).with_context(
                allowed_company_ids=company.ids,
            )._visible_menu_ids(debug=False)
            for (
                menu_xmlid,
                action_xmlid,
                expected_model,
            ) in (
                (
                    'smart_construction_core.menu_sc_material_purchase_request',
                    'smart_construction_core.action_sc_material_purchase_request',
                    'sc.material.purchase.request',
                ),
                (
                    'smart_construction_core.menu_sc_material_rfq',
                    'smart_construction_core.action_sc_material_rfq',
                    'sc.material.rfq',
                ),
            ):
                menu = self.env.ref(menu_xmlid)
                action = self.env.ref(action_xmlid)
                self.assertEqual(menu.action, action)
                self.assertEqual(action.res_model, expected_model)
                self.assertIn(menu.id, visible_menu_ids)
                menu_external = menu.get_external_id().get(menu.id)
                action_external = action.get_external_id().get(action.id)
                scene_key = native_delegate_scene_key(
                    menu_id=menu.id,
                    action_id=action.id,
                    menu_xmlid=menu_external,
                    action_xmlid=action_external,
                )
                role_env = menu.with_user(purchase_manager).with_context(
                    allowed_company_ids=company.ids,
                ).env
                response = UiContractV2Handler(
                    role_env,
                    su_env=role_env['ir.model'].sudo().env,
                ).handle({
                    'op': 'action_open',
                    'model': action.res_model,
                    'action_id': action.id,
                    'menu_id': menu.id,
                    'scene_key': scene_key,
                    'view_type': 'tree',
                    'client_type': 'web_pc',
                    'accepted_contract_versions': ['2.7.x'],
                    'client_contract_capabilities': list(
                        WEB_CLIENT_CONTRACT_CAPABILITIES
                    ),
                    'delivery_profile': 'full',
                    'context': {'company_id': company.id},
                })
                envelope = (
                    response.to_legacy_dict()
                    if hasattr(response, 'to_legacy_dict')
                    else response
                )
                self.assertTrue(
                    envelope.get('ok', True),
                    envelope.get('error'),
                )
                contract = envelope['data']
                scene = contract['sceneEnvelope']
                target = scene['nativeTarget']
                self.assertEqual(scene['identity']['key'], scene_key)
                self.assertEqual(
                    (
                        target['model'],
                        target['menuId'],
                        target['actionId'],
                    ),
                    (expected_model, menu.id, action.id),
                )
            scene_fixture.rollback()

    def _assert_role_authority_and_user_import_boundaries(self):
        from odoo.addons.smart_core.handlers.api_data_import import (
            ApiDataImportHandler,
        )

        company = self.env['res.company'].sudo().create({
            'name': 'B02 registered enterprise',
        })
        maintenance_secret = 'd' * 64
        with patch.dict(os.environ, {
            'SC_TENANT_PAYLOAD_MAINTENANCE_CAPABILITY': maintenance_secret,
        }):
            registration = self.env[
                'sc.tenant.company.registration'
            ].with_user(SUPERUSER_ID).with_context(
                sc_tenant_payload_import=True,
                sc_tenant_payload_maintenance_capability=maintenance_secret,
            ).create({
                'tenant_key': 'b02-role-authority-space',
                'company_id': company.id,
                'source_module': 'scenario_direct_entry_test',
                'source_external_key': 'b02-role-authority-space',
            })
        self.assertEqual(registration.data_purpose, 'customer')
        self.assertEqual(registration.company_id, company)
        Users = self.env['res.users'].sudo().with_context(no_reset_password=True)
        Roles = self.env['sc.business.role'].sudo()
        Versions = self.env['sc.business.role.version'].sudo()
        Assignments = self.env['sc.user.role.assignment']
        base_group = self.env.ref('base.group_user')
        config_group = self.env.ref(
            'smart_construction_core.group_sc_cap_business_config_admin'
        )
        full_role_group = self.env.ref(
            'smart_construction_core.group_sc_business_full'
        )
        full_capability_group = self.env.ref(
            'smart_construction_core.group_sc_cap_business_full'
        )
        data_read_group = self.env.ref(
            'smart_construction_core.group_sc_cap_data_read'
        )
        contact_manager_group = self.env.ref(
            'smart_construction_core.group_sc_cap_contact_manager'
        )
        configuration_approver_group = self.env.ref(
            'smart_construction_core.group_sc_cap_configuration_approver'
        )
        hr_user_group = self.env.ref('hr.group_hr_user')
        finance_manager_group = self.env.ref(
            'smart_construction_core.group_sc_cap_finance_manager'
        )
        from ..services.role_catalog_contract import (
            load_database_role_contract,
        )
        role_catalog = load_database_role_contract(
            self.env,
            published=False,
        )['payload']['role_catalog']
        standard_enterprise_role_codes = {
            'owner',
            'executive',
            'business_config_admin',
            'operation_user',
            'operation_manager',
            'pm',
            'project_member',
            'contract_manager',
            'cost',
            'purchase_user',
            'purchase_manager',
            'material_user',
            'material_manager',
            'settlement_user',
            'settlement_manager',
            'finance_user',
            'finance',
            'accounting',
            'partner_manager',
        }
        enterprise_role_contracts = {
            row['role_code']: row
            for row in role_catalog['default_roles']
            if row.get('enterprise_role') is True
        }
        special_identity_contracts = {
            row['role_code']: row
            for row in role_catalog['default_roles']
            if row.get('enterprise_role') is not True
        }
        self.assertEqual(
            set(enterprise_role_contracts),
            standard_enterprise_role_codes,
        )
        self.assertEqual(len(enterprise_role_contracts), 19)
        self.assertEqual(
            set(special_identity_contracts),
            {'system_admin', 'experience', 'business_full'},
        )
        for role_code, definition in enterprise_role_contracts.items():
            with self.subTest(enterprise_role=role_code):
                self.assertTrue(definition['description'].strip())
                self.assertTrue(definition['prohibited_responsibilities'])
                self.assertTrue(definition['project_data_scope'].strip())
                self.assertEqual(
                    definition['approval_handling'],
                    'enterprise_rules',
                )
                self.assertTrue(
                    set(definition['project_amount_access'])
                    <= {'operating', 'funding', 'cost_profit'}
                )
        config_role_contract = next(
            row for row in role_catalog['default_roles']
            if row['role_code'] == 'business_config_admin'
        )
        self.assertEqual(config_role_contract['label'], '业务配置管理员')
        self.assertEqual(config_role_contract['business_capabilities'], [])
        self.assertFalse(config_role_contract['exclusive_surface'])
        effective_config_groups = config_group | config_group.trans_implied_ids
        for removed_group in (
            full_role_group,
            full_capability_group,
            data_read_group,
            contact_manager_group,
            configuration_approver_group,
            hr_user_group,
        ):
            self.assertNotIn(removed_group, effective_config_groups)
        self.assertEqual(
            self.env['sc.approval.policy']._group_for_approval_scope(
                'business_admin'
            ),
            configuration_approver_group,
        )
        for action_xmlid in (
            'smart_construction_core.action_sc_workflow_instance',
            'smart_construction_core.action_sc_payroll_management',
            'smart_construction_core.action_sc_salary_summary',
            'smart_construction_core.action_sc_product_office_asset_v1',
            'smart_construction_core.action_sc_product_social_fund_v1',
            'smart_construction_core.action_sc_partner_business_fact_line',
        ):
            self.assertNotIn(
                config_group,
                self.env.ref(action_xmlid).groups_id,
                action_xmlid,
            )
        for action_xmlid in (
            'smart_construction_core.action_sc_organization_department',
            'smart_construction_core.action_sc_product_job_management_v1',
            'smart_construction_core.action_sc_approval_policy',
            'smart_construction_core.action_business_role',
            'smart_construction_core.action_sc_product_data_permission_v1',
            'smart_construction_core.action_sc_product_system_parameter_v1',
        ):
            self.assertIn(
                config_group,
                self.env.ref(action_xmlid).groups_id,
                action_xmlid,
            )

        def make_user(login, groups, managed=True):
            return Users.create({
                'name': login,
                'login': login,
                'email': '%s@example.invalid' % login,
                'password': 'B02-test-password-%s' % login,
                'company_id': company.id,
                'company_ids': [(6, 0, company.ids)],
                'groups_id': [(6, 0, [group.id for group in groups])],
                'sc_runtime_user_managed': managed,
            })

        config_admin = make_user(
            'b02_config_admin',
            [base_group, config_group],
        )
        managed_config_admin = make_user(
            'b03_managed_config_admin',
            [base_group, self.env.ref(
                'smart_construction_core.group_sc_role_business_admin'
            )],
        )
        managed_config_groups = (
            managed_config_admin.groups_id
            | managed_config_admin.groups_id.trans_implied_ids
        )
        self.assertIn(config_group, managed_config_groups)
        for removed_group in (
            full_role_group,
            full_capability_group,
            data_read_group,
            contact_manager_group,
            configuration_approver_group,
            hr_user_group,
        ):
            self.assertNotIn(removed_group, managed_config_groups)
        for model_name, operation in (
            ('construction.contract', 'read'),
            ('payment.request', 'read'),
            ('sc.material.outbound', 'read'),
            ('sc.equipment.plan', 'read'),
            ('sc.settlement.order', 'read'),
            ('sc.tax.filing', 'read'),
            ('sc.labor.subcontract.report', 'read'),
        ):
            self.assertFalse(
                self.env[model_name].with_user(config_admin).check_access_rights(
                    operation,
                    raise_exception=False,
                ),
                model_name,
            )
        self.assertTrue(
            self.env['project.project'].with_user(config_admin).check_access_rights(
                'read',
                raise_exception=False,
            )
        )
        self.assertFalse(
            self.env['project.project'].with_user(config_admin).check_access_rights(
                'create',
                raise_exception=False,
            )
        )
        self.assertTrue(
            self.env['sc.dictionary'].with_user(config_admin).check_access_rights(
                'create',
                raise_exception=False,
            )
        )
        self.assertTrue(
            self.env['hr.employee'].with_user(config_admin).check_access_rights(
                'create',
                raise_exception=False,
            )
        )
        department = self.env['hr.department'].with_user(config_admin).create({
            'name': 'B03 企业配置部',
            'company_id': company.id,
        })
        self.assertEqual(department.company_id, company)
        dictionary = self.env['sc.dictionary'].with_user(config_admin).create({
            'type': 'fee_type',
            'code': 'B03_PROBE',
            'name': 'B03 配置字典',
        })
        self.assertEqual(dictionary.code, 'B03_PROBE')
        approval_probe = self.env['sc.approval.policy'].with_user(
            config_admin
        ).with_context(allowed_company_ids=company.ids).create({
            'name': 'B03 configuration administrator approval probe',
            'company_id': company.id,
            'target_model': 'project.project',
            'approval_required': False,
            'mode': 'none',
        })
        self.assertEqual(approval_probe.company_id, company)
        finance_target = make_user('b02_finance_target', [base_group])
        project_target = make_user('b02_project_target', [base_group])
        member_user = make_user('b04a_project_member', [base_group])
        purchase_target = make_user('b04b_purchase_target', [base_group])
        purchase_manager_target = make_user(
            'b04b_purchase_manager_target',
            [base_group],
        )
        material_target = make_user('b04b_material_target', [base_group])
        material_manager_target = make_user(
            'b04b_material_manager_target',
            [base_group],
        )
        scope_target = make_user('b02_scope_target', [base_group])
        shrink_target = make_user('b02_shrink_target', [base_group])
        project = self.env['project.project'].sudo().create({
            'name': 'B03 project scope selection',
            'project_code': 'B03-SCOPE-001',
            'company_id': company.id,
            'budget_total': 1250000.0,
            'cost_committed': 320000.0,
            'cost_actual': 210000.0,
        })
        unjoined_project = self.env['project.project'].sudo().create({
            'name': 'B04A unjoined project',
            'project_code': 'B04A-UNJOINED-001',
            'company_id': company.id,
        })
        uom = self.env.ref('uom.product_uom_unit')
        boq_version = self.env['project.boq.version'].sudo().create({
            'name': 'B04A joined BOQ',
            'code': 'B04A-JOINED-V1',
            'project_id': project.id,
        })
        boq_line = self.env['project.boq.line'].sudo().create({
            'project_id': project.id,
            'version_id': boq_version.id,
            'code': 'B04A-QUANTITY',
            'name': 'B04A synthetic construction quantity',
            'quantity': 12.0,
            'price': 125.0,
            'uom_id': uom.id,
        })
        unjoined_version = self.env['project.boq.version'].sudo().create({
            'name': 'B04A unjoined BOQ',
            'code': 'B04A-UNJOINED-V1',
            'project_id': unjoined_project.id,
        })
        unjoined_boq_line = self.env['project.boq.line'].sudo().create({
            'project_id': unjoined_project.id,
            'version_id': unjoined_version.id,
            'code': 'B04A-UNAUTHORIZED',
            'name': 'B04A hidden quantity',
            'quantity': 3.0,
            'price': 50.0,
            'uom_id': uom.id,
        })
        config_project = project.with_user(config_admin).with_context(
            allowed_company_ids=company.ids,
        )
        self.assertEqual(
            config_project.read([
                'name',
                'project_code',
                'company_id',
                'lifecycle_state',
            ])[0]['name'],
            'B03 project scope selection',
        )
        project_financial_fields = (
            'analytic_account_balance',
            'budget_total',
            'cost_committed',
            'cost_actual',
            'cost_variance',
            'pay_contract_total',
            'pay_settlement_total',
            'pay_paid_total',
            'pay_unpaid_total',
            'funding_cap_amount',
            'funding_reserved_amount',
            'funding_remaining_amount',
            'boq_amount_total',
            'boq_amount_building',
            'boq_amount_installation',
            'boq_amount_leaf_total',
            'budget_active_cost_target',
            'budget_active_revenue_target',
            'cost_ledger_amount_actual',
            'cost_budget_gap',
            'contract_amount',
            'subcontract_amount',
            'contract_income_total',
            'contract_expense_total',
            'dashboard_revenue_actual',
            'dashboard_cost_actual',
            'dashboard_profit_actual',
            'dashboard_invoice_amount',
            'dashboard_payment_in',
            'dashboard_payment_out',
        )
        project_operation_fields = {
            'pay_contract_total',
            'pay_settlement_total',
            'contract_amount',
            'subcontract_amount',
            'contract_income_total',
            'contract_expense_total',
            'dashboard_revenue_actual',
            'dashboard_invoice_amount',
        }
        project_funding_fields = {
            'pay_paid_total',
            'pay_unpaid_total',
            'funding_cap_amount',
            'funding_reserved_amount',
            'funding_remaining_amount',
            'dashboard_payment_in',
            'dashboard_payment_out',
        }
        project_cost_profit_fields = (
            set(project_financial_fields)
            - project_operation_fields
            - project_funding_fields
        )
        project_derived_financial_fields = {
            'cost_actual_pct',
            'cost_commit_pct',
            'health_state',
            'dashboard_alert_1',
            'dashboard_alert_2',
            'dashboard_alert_3',
        }
        self.assertEqual(
            {
                name
                for name, field in self.env['project.project']._fields.items()
                if field.type == 'monetary'
            },
            set(project_financial_fields),
        )
        self.assertEqual(
            set(project_financial_fields),
            (
                project_operation_fields
                | project_funding_fields
                | project_cost_profit_fields
            ),
        )
        self.assertFalse(
            project_operation_fields & project_funding_fields
            or project_operation_fields & project_cost_profit_fields
            or project_funding_fields & project_cost_profit_fields
        )
        self.assertFalse(
            set(project_financial_fields)
            & set(config_project.fields_get(project_financial_fields))
        )
        for field_name in project_financial_fields:
            with self.subTest(field=field_name):
                with self.assertRaises(AccessError):
                    config_project.read([field_name])
        self.assertFalse(
            set(project_derived_financial_fields)
            & set(config_project.fields_get(project_derived_financial_fields))
        )
        for field_name in project_derived_financial_fields:
            with self.subTest(derived_field=field_name):
                with self.assertRaises(AccessError):
                    config_project.read([field_name])
        member_scope = self.env['sc.project.member.assignment'].with_user(
            config_admin
        ).with_context(
            allowed_company_ids=company.ids,
        ).create({
            'project_id': project.id,
            'user_id': scope_target.id,
            'source': 'manual',
        })
        self.assertEqual(member_scope.project_id, project)
        self.assertEqual(member_scope.user_id, scope_target)
        reviewer = make_user(
            'b02_approval_reviewer',
            [base_group, finance_manager_group],
        )
        Roles.import_product_default_roles(company_ids=[company.id])
        product_roles = {
            role.code: role
            for role in Roles.search([
                ('company_id', '=', company.id),
                ('source_kind', '=', 'product_default'),
            ])
        }
        self.assertEqual(
            set(product_roles),
            standard_enterprise_role_codes,
        )
        for role_code, role in product_roles.items():
            definition = enterprise_role_contracts[role_code]
            version = role.current_version_id
            snapshot = version.sudo().authority_snapshot
            with self.subTest(installed_role=role_code):
                self.assertEqual(role.name, definition['label'])
                self.assertEqual(
                    role.description,
                    definition['description'],
                )
                self.assertEqual(
                    version.company_scope_mode,
                    definition['company_scope_mode'],
                )
                self.assertEqual(
                    version.operation_strategy_scope,
                    definition['operation_strategy_scope'],
                )
                self.assertTrue(snapshot['enterprise_role'])
                self.assertEqual(
                    snapshot['description'],
                    definition['description'],
                )
                self.assertEqual(
                    snapshot['prohibited_responsibilities'],
                    definition['prohibited_responsibilities'],
                )
                self.assertEqual(
                    snapshot['project_amount_access'],
                    definition['project_amount_access'],
                )
                self.assertEqual(
                    snapshot['project_data_scope'],
                    definition['project_data_scope'],
                )
                self.assertEqual(
                    snapshot['approval_handling'],
                    definition['approval_handling'],
                )

        purchase_manager_snapshot = (
            product_roles['purchase_manager']
            .current_version_id.sudo()
            .authority_snapshot
        )
        purchase_manager_capability_groups = set(
            purchase_manager_snapshot['capability_group_xmlids']
        )
        self.assertTrue(
            {
                'smart_construction_core.group_sc_cap_purchase_read',
                'smart_construction_core.group_sc_cap_purchase_user',
                'smart_construction_core.group_sc_cap_purchase_manager',
            }.issubset(purchase_manager_capability_groups)
        )
        for forbidden_group_xmlid in (
            'smart_construction_core.group_sc_cap_material_manager',
            'smart_construction_core.group_sc_cap_finance_manager',
            'smart_construction_core.group_sc_cap_accounting_manager',
            'smart_construction_core.group_sc_cap_business_config_admin',
        ):
            self.assertNotIn(
                forbidden_group_xmlid,
                purchase_manager_capability_groups,
            )
        self.assertEqual(
            set(purchase_manager_snapshot['business_capabilities']),
            {
                'project.view',
                'purchase.approve',
                'purchase.operate',
                'purchase.view',
            },
        )
        purchase_policy = self.env.ref(
            'smart_construction_core.approval_policy_purchase_order'
        )
        purchase_step = self.env.ref(
            'smart_construction_core.approval_step_purchase_order_10'
        )
        self.assertFalse(purchase_policy.approval_required)
        self.assertEqual(purchase_policy.mode, 'none')
        self.assertEqual(
            purchase_policy.manager_group_id,
            self.env.ref(
                'smart_construction_core.group_sc_cap_purchase_manager'
            ),
        )
        self.assertEqual(purchase_step.policy_id, purchase_policy)
        self.assertEqual(
            purchase_step.approve_group_id,
            self.env.ref(
                'smart_construction_core.group_sc_cap_purchase_manager'
            ),
        )

        def assign_and_activate(role, user):
            assignment = Assignments.with_user(config_admin).with_context(
                allowed_company_ids=company.ids
            ).create({
                'role_id': role.id,
                'user_id': user.id,
            })
            assignment.action_activate()
            assignment.invalidate_recordset()
            self.assertEqual(assignment.state, 'active', assignment.role_id.code)
            return assignment

        # B02-01/B02-02: a configuration administrator may assign normal
        # business roles to other company users, including capabilities the
        # administrator does not personally use for operational handling.
        project_assignment = assign_and_activate(
            product_roles['pm'],
            project_target,
        )
        finance_assignment = assign_and_activate(
            product_roles['finance'],
            finance_target,
        )
        member_assignment = assign_and_activate(
            product_roles['project_member'],
            member_user,
        )
        self.assertIn(
            project_assignment._source(),
            project_target.sudo().sc_group_authority_state['sources'],
        )
        self.assertIn(
            finance_assignment._source(),
            finance_target.sudo().sc_group_authority_state['sources'],
        )

        # Standard purchase and material roles receive the declared company
        # project selection range, but their professional model access must
        # not carry contract settlement or payment information.
        purchase_assignment = assign_and_activate(
            product_roles['purchase_user'],
            purchase_target,
        )
        purchase_manager_assignment = assign_and_activate(
            product_roles['purchase_manager'],
            purchase_manager_target,
        )
        material_assignment = assign_and_activate(
            product_roles['material_user'],
            material_target,
        )
        material_manager_assignment = assign_and_activate(
            product_roles['material_manager'],
            material_manager_target,
        )
        purchase_approval_group = self.env.ref(
            'smart_construction_core.group_sc_cap_purchase_manager'
        )
        for role_code, target_user in (
            ('purchase_user', purchase_target),
            ('material_manager', material_manager_target),
        ):
            target_user.invalidate_recordset()
            self.assertFalse(
                target_user.has_group(
                    'smart_construction_core.group_sc_cap_purchase_manager'
                ),
                role_code,
            )
        purchase_manager_target.invalidate_recordset()
        self.assertTrue(
            purchase_manager_target.has_group(
                'smart_construction_core.group_sc_cap_purchase_manager'
            )
        )
        self.assertIn(
            purchase_manager_assignment._source(),
            purchase_manager_target.sudo().sc_group_authority_state['sources'],
        )
        self._assert_purchase_manager_procurement_scene_reachability(
            purchase_manager_target,
            company,
        )
        procurement_material_targets = (
            ('purchase_user', purchase_target, purchase_assignment),
            (
                'purchase_manager',
                purchase_manager_target,
                purchase_manager_assignment,
            ),
            ('material_user', material_target, material_assignment),
            (
                'material_manager',
                material_manager_target,
                material_manager_assignment,
            ),
        )
        for role_code, target_user, _assignment in procurement_material_targets:
            target_user.invalidate_recordset()
            self.assertTrue(
                target_user.has_group(
                    'smart_construction_core.group_sc_cap_project_company_read'
                ),
                role_code,
            )
            scope = self.env[
                'sc.project.member.assignment'
            ].with_user(config_admin).with_context(
                allowed_company_ids=company.ids,
            ).create({
                'project_id': project.id,
                'user_id': target_user.id,
                'source': 'manual',
            })
            self.assertTrue(scope._sc_is_follower(), role_code)

        boundary_partner = self.env['res.partner'].sudo().create({
            'name': 'B04B material and settlement counterparty',
            'supplier_rank': 1,
        })
        boundary_contract = self.env['construction.contract'].sudo().create({
            'subject': 'B04B restricted contract reference',
            'type': 'in',
            'project_id': project.id,
            'partner_id': boundary_partner.id,
        })
        boundary_settlement = self.env['sc.material.settlement'].sudo().create({
            'project_id': project.id,
            'supplier_id': boundary_partner.id,
        })
        boundary_payment = self.env['payment.request'].sudo().create({
            'name': 'B04B restricted payment reference',
            'type': 'pay',
            'project_id': project.id,
            'partner_id': boundary_partner.id,
            'contract_id': boundary_contract.id,
            'material_settlement_id': boundary_settlement.id,
            'amount': 2500.0,
        })
        self.assertTrue(boundary_payment)
        unauthorized_company = self.env['res.company'].sudo().create({
            'name': 'B04B unauthorized project company',
        })
        unauthorized_project = self.env['project.project'].sudo().create({
            'name': 'B04B unauthorized company project',
            'company_id': unauthorized_company.id,
        })

        for role_code, target_user, _assignment in procurement_material_targets:
            target_context = {
                'allowed_company_ids': company.ids,
            }
            target_project = project.with_user(target_user).with_context(
                **target_context
            )
            self.assertEqual(
                target_project.read(['name', 'project_code'])[0]['name'],
                'B03 project scope selection',
                role_code,
            )
            target_contract = boundary_contract.with_user(
                target_user
            ).with_context(**target_context)
            contract_amount_fields = (
                'amount_total',
                'amount_final',
                'settlement_amount',
                'paid_amount',
                'unpaid_amount',
                'cash_balance',
            )
            self.assertFalse(
                set(contract_amount_fields)
                & set(
                    self.env['construction.contract'].with_user(
                        target_user
                    ).with_context(**target_context).fields_get(
                        contract_amount_fields
                    )
                ),
                role_code,
            )
            for field_name in contract_amount_fields:
                with self.subTest(
                    role=role_code,
                    contract_field=field_name,
                ):
                    with self.assertRaises(AccessError):
                        target_contract.read([field_name])
            self.assertFalse(
                self.env['payment.request'].with_user(
                    target_user
                ).with_context(**target_context).check_access_rights(
                    'read',
                    raise_exception=False,
                ),
                role_code,
            )
            target_settlement = boundary_settlement.with_user(
                target_user
            ).with_context(**target_context)
            for field_name in (
                'payment_request_id',
                'payment_request_count',
                'payment_requested_amount',
                'payment_paid_amount',
                'payment_remaining_amount',
            ):
                with self.subTest(
                    role=role_code,
                    settlement_field=field_name,
                ):
                    with self.assertRaises(AccessError):
                        target_settlement.read([field_name])
            visible_project_ids = self.env['project.project'].with_user(
                target_user
            ).with_context(**target_context).search([
                (
                    'id',
                    'in',
                    [
                        unjoined_project.id,
                        unauthorized_project.id,
                    ],
                ),
            ]).ids
            self.assertIn(unjoined_project.id, visible_project_ids, role_code)
            self.assertNotIn(
                unauthorized_project.id,
                visible_project_ids,
                role_code,
            )

        purchase_order = self.env['purchase.order'].with_user(
            purchase_target
        ).with_context(
            allowed_company_ids=company.ids,
        ).create({
            'partner_id': boundary_partner.id,
            'project_id': project.id,
        })
        self.assertEqual(purchase_order.project_id, project)
        purchase_manager_order = self.env['purchase.order'].with_user(
            purchase_manager_target
        ).with_context(
            allowed_company_ids=company.ids,
        ).create({
            'partner_id': boundary_partner.id,
            'project_id': project.id,
        })
        self.assertEqual(purchase_manager_order.project_id, project)
        material_acceptance = self.env[
            'sc.material.acceptance'
        ].with_user(material_target).with_context(
            allowed_company_ids=company.ids,
        ).create({
            'project_id': project.id,
            'supplier_id': boundary_partner.id,
        })
        self.assertEqual(material_acceptance.project_id, project)
        self.assertEqual(
            self.env['sc.material.acceptance'].with_user(
                material_manager_target
            ).with_context(
                allowed_company_ids=company.ids,
            ).search([
                ('id', '=', material_acceptance.id),
            ]).ids,
            [material_acceptance.id],
        )

        # Payment-request entry actions may use sudo only to identify related
        # records. Every returned record identity must be re-read through the
        # current user's ACL and record rules.
        payment_scope_user = make_user(
            'b04b_payment_scope_user',
            [
                base_group,
                self.env.ref(
                    'smart_construction_core.group_sc_cap_material_manager'
                ),
                self.env.ref(
                    'smart_construction_core.group_sc_cap_project_manager'
                ),
            ],
        )
        self.assertTrue(
            self.env['payment.request'].with_user(
                payment_scope_user
            ).check_access_rights('read', raise_exception=False)
        )
        settlement_product = self.env['product.product'].sudo().create({
            'name': 'B04B material payment summary product',
            'uom_id': uom.id,
            'uom_po_id': uom.id,
        })

        def settlement_line(product, amount):
            return [(0, 0, {
                'product_id': product.id,
                'product_uom_id': uom.id,
                'qty': 1.0,
                'unit_price': amount,
                'tax_rate': 0.0,
            })]

        boundary_settlement.sudo().write({
            'line_ids': settlement_line(settlement_product, 5000.0),
        })
        project.sudo().write({'user_id': payment_scope_user.id})
        payment_user_context = {'allowed_company_ids': company.ids}
        boundary_for_scope = boundary_settlement.with_user(
            payment_scope_user
        ).with_context(**payment_user_context)
        single_payment_action = boundary_for_scope.action_open_payment_request()
        self.assertEqual(single_payment_action['res_id'], boundary_payment.id)
        self.assertEqual(
            single_payment_action['domain'],
            [('id', '=', boundary_payment.id)],
        )

        boundary_payment_two = self.env['payment.request'].sudo().create({
            'name': 'B04B second readable payment reference',
            'type': 'pay',
            'project_id': project.id,
            'partner_id': boundary_partner.id,
            'contract_id': boundary_contract.id,
            'material_settlement_id': boundary_settlement.id,
            'amount': 1000.0,
        })
        multi_payment_action = boundary_for_scope.action_open_payment_request()
        self.assertEqual(multi_payment_action['res_model'], 'payment.request')
        self.assertEqual(
            set(multi_payment_action['domain'][0][2]),
            {boundary_payment.id, boundary_payment_two.id},
        )

        batch_settlement = self.env['sc.material.settlement'].sudo().create({
            'project_id': project.id,
            'supplier_id': boundary_partner.id,
            'line_ids': settlement_line(settlement_product, 3000.0),
        })
        batch_payment = self.env['payment.request'].sudo().create({
            'name': 'B04B batch summary payment reference',
            'type': 'pay',
            'project_id': project.id,
            'partner_id': boundary_partner.id,
            'material_settlement_id': batch_settlement.id,
            'amount': 1500.0,
        })
        hidden_settlement = self.env['sc.material.settlement'].sudo().create({
            'project_id': unjoined_project.id,
            'supplier_id': boundary_partner.id,
            'line_ids': settlement_line(settlement_product, 1000.0),
        })
        hidden_payment = self.env['payment.request'].sudo().create({
            'name': 'B04B hidden payment reference',
            'type': 'pay',
            'project_id': unjoined_project.id,
            'partner_id': boundary_partner.id,
            'material_settlement_id': hidden_settlement.id,
            'amount': 700.0,
        })
        self.assertEqual(
            boundary_for_scope._sc_user_readable_payment_requests(
                boundary_payment | hidden_payment
            ).ids,
            [boundary_payment.id],
        )

        hidden_payment_action = hidden_settlement.with_user(
            payment_scope_user
        ).with_context(**payment_user_context).action_open_payment_request()
        self.assertEqual(
            hidden_payment_action.get('tag'),
            'display_notification',
        )
        self.assertNotIn('res_id', hidden_payment_action)
        self.assertNotIn('domain', hidden_payment_action)

        no_acl_payment_action = boundary_settlement.with_user(
            material_manager_target
        ).with_context(
            allowed_company_ids=company.ids,
        ).action_open_payment_request()
        self.assertEqual(
            no_acl_payment_action.get('tag'),
            'display_notification',
        )
        self.assertNotIn('res_id', no_acl_payment_action)
        self.assertNotIn('domain', no_acl_payment_action)

        creation_settlement = self.env['sc.material.settlement'].sudo().create({
            'project_id': project.id,
            'supplier_id': boundary_partner.id,
            'line_ids': settlement_line(settlement_product, 600.0),
        })
        creation_settlement._write_cost_source_state({'state': 'confirmed'})
        creation_action = creation_settlement.with_user(
            material_manager_target
        ).with_context(
            allowed_company_ids=company.ids,
        ).action_create_remaining_payment_request()
        self.assertEqual(
            creation_action.get('tag'),
            'display_notification',
        )
        self.assertNotIn('res_id', creation_action)
        self.assertNotIn('domain', creation_action)
        generated_request = self.env['payment.request'].sudo().search([
            ('material_settlement_id', '=', creation_settlement.id),
        ])
        self.assertEqual(len(generated_request), 1)

        summary_settlements = (
            boundary_settlement | batch_settlement | hidden_settlement
        ).sudo()
        for settlement in summary_settlements:
            settlement._write_cost_source_state({'state': 'confirmed'})
        ledger_amounts = {
            boundary_payment.id: 1200.0,
            boundary_payment_two.id: 800.0,
            batch_payment.id: 600.0,
            hidden_payment.id: 200.0,
        }
        self.env.cr.execute(
            "UPDATE payment_request SET state='approved', validation_status='validated' WHERE id IN %s",
            [tuple(ledger_amounts)],
        )
        requests_for_summary = (
            boundary_payment
            | boundary_payment_two
            | batch_payment
            | hidden_payment
        )
        requests_for_summary.invalidate_recordset(
            ['state', 'validation_status']
        )
        for request in requests_for_summary:
            request.sudo()._ensure_payment_ledger(
                amount=ledger_amounts[request.id],
            )

        payment_request_model = type(self.env['payment.request'])
        original_paid_amount_map = (
            payment_request_model._canonical_payment_paid_amount_map
        )
        paid_amount_map_calls = []

        def tracked_paid_amount_map(requests):
            paid_amount_map_calls.append(tuple(requests.ids))
            return original_paid_amount_map(requests)

        with patch.object(
            payment_request_model,
            '_canonical_payment_paid_amount_map',
            new=tracked_paid_amount_map,
        ):
            summary_settlements._compute_payment_summary()
            summary_values = {
                record.id: (
                    record.payment_request_count,
                    record.payment_requested_amount,
                    record.payment_paid_amount,
                    record.payment_remaining_amount,
                )
                for record in summary_settlements
            }
        self.assertEqual(len(paid_amount_map_calls), 1)
        self.assertEqual(
            set(paid_amount_map_calls[0]),
            {
                boundary_payment.id,
                boundary_payment_two.id,
                batch_payment.id,
                hidden_payment.id,
            },
        )
        self.assertEqual(
            summary_values[boundary_settlement.id],
            (2, 3500.0, 2000.0, 3000.0),
        )
        self.assertEqual(
            summary_values[batch_settlement.id],
            (1, 1500.0, 600.0, 2400.0),
        )
        self.assertEqual(
            summary_values[hidden_settlement.id],
            (1, 700.0, 200.0, 800.0),
        )

        for role_code, target_user, assignment in procurement_material_targets:
            assignment.action_revoke()
            assignment.invalidate_recordset()
            target_user.invalidate_recordset()
            self.assertEqual(assignment.state, 'revoked')
            self.assertFalse(
                target_user.has_group(
                    'smart_construction_core.group_sc_cap_project_company_read'
                )
            )
            self.assertFalse(
                target_user.has_group(
                    'smart_construction_core.group_sc_cap_purchase_manager'
                ),
                role_code,
            )
            with self.assertRaises(AccessError):
                if role_code in {'purchase_user', 'purchase_manager'}:
                    self.env['purchase.order'].with_user(
                        target_user
                    ).with_context(
                        allowed_company_ids=company.ids,
                    ).create({
                        'partner_id': boundary_partner.id,
                        'project_id': project.id,
                    })
                else:
                    self.env['sc.material.acceptance'].with_user(
                        target_user
                    ).with_context(
                        allowed_company_ids=company.ids,
                    ).create({
                        'project_id': project.id,
                        'supplier_id': boundary_partner.id,
                    })

        # A project member receives project access through the formal member
        # relation. The responsible project user is a different principal, so
        # this does not exercise the project-owner record-rule shortcut.
        project.sudo().write({'user_id': project_target.id})
        project_member_scope = self.env[
            'sc.project.member.assignment'
        ].with_user(config_admin).with_context(
            allowed_company_ids=company.ids,
        ).create({
            'project_id': project.id,
            'user_id': member_user.id,
            'source': 'manual',
        })
        self.assertTrue(project_member_scope._sc_is_follower())
        self.assertNotEqual(project.user_id, project_member_scope.user_id)
        member_project = project.with_user(member_user).with_context(
            allowed_company_ids=company.ids,
        )
        self.assertEqual(
            member_project.read([
                'name',
                'project_code',
                'company_id',
                'lifecycle_state',
            ])[0]['name'],
            'B03 project scope selection',
        )
        member_task = self.env['project.task'].with_user(
            member_user
        ).with_context(
            allowed_company_ids=company.ids,
        ).create({
            'name': 'B04A project member task',
            'project_id': project.id,
        })
        self.assertEqual(member_task.project_id, project)
        with self.assertRaises(AccessError):
            member_task.read(['boq_amount_total'])
        for field_name in project_financial_fields:
            with self.subTest(member_field=field_name):
                with self.assertRaises(AccessError):
                    member_project.read([field_name])
        for field_name in project_derived_financial_fields:
            with self.subTest(member_derived_field=field_name):
                with self.assertRaises(AccessError):
                    member_project.read([field_name])

        member_boq_line = boq_line.with_user(member_user).with_context(
            allowed_company_ids=company.ids,
        )
        self.assertEqual(
            member_boq_line.read(['name', 'quantity'])[0]['quantity'],
            12.0,
        )
        for field_name in (
            'allocated_amount',
            'unallocated_amount',
            'price',
            'imported_amount',
            'calculated_amount',
            'amount_variance',
            'source_calc_base',
            'source_rate',
            'amount',
            'amount_leaf',
            'base_labor_unit',
            'base_machine_unit',
        ):
            with self.subTest(boq_pricing_field=field_name):
                with self.assertRaises(AccessError):
                    member_boq_line.read([field_name])
        with self.assertRaises(AccessError):
            unjoined_boq_line.with_user(member_user).with_context(
                allowed_company_ids=company.ids,
            ).read(['quantity'])

        work_breakdown = self.env[
            'construction.work.breakdown'
        ].sudo().create({
            'name': 'B04A execution package',
            'project_id': project.id,
        })
        execution_scope = self.env[
            'construction.execution.scope'
        ].sudo().create({
            'project_id': project.id,
            'wbs_id': work_breakdown.id,
        })
        site_variation = self.env['sc.site.variation'].sudo().create({
            'name': 'B04A-SV-001',
            'subject': 'B04A synthetic site variation',
            'project_id': project.id,
            'estimated_amount_delta': 750.0,
        })
        for record, field_name in (
            (work_breakdown, 'boq_amount_total'),
            (execution_scope, 'allocated_amount'),
            (site_variation, 'estimated_amount_delta'),
        ):
            with self.subTest(
                restricted_amount_model=record._name,
                restricted_amount_field=field_name,
            ):
                with self.assertRaises(AccessError):
                    record.with_user(member_user).with_context(
                        allowed_company_ids=company.ids,
                    ).read([field_name])

        for model_name in (
            'project.boq.version',
            'project.boq.import.batch',
            'project.boq.allocation',
            'sc.settlement.order',
            'sc.settlement.adjustment',
            'sc.hr.payroll.document',
            'sc.hr.salary.payment',
            'sc.interfund.movement.fact',
            'sc.finance.business.fact',
            'sc.finance.project.counterparty.position',
            'sc.expense.claim',
            'sc.financing.loan',
            'sc.team.loan.deduction.workspace',
            'tender.bid',
            'tender.doc.purchase',
            'sc.operating.metrics.project',
            'sc.tax.certificate.registration',
            'sc.labor.subcontract.report',
        ):
            with self.subTest(restricted_professional_model=model_name):
                with self.assertRaises(AccessError):
                    self.env[model_name].with_user(member_user).with_context(
                        allowed_company_ids=company.ids,
                    ).search([])

        project_menu = self.env.ref(
            'smart_construction_core.menu_sc_project_project'
        )
        project_action = self.env.ref(
            'smart_construction_core.action_sc_project_list'
        )
        member_contract_result = UiContractV2Handler(
            self.env(user=member_user.id),
            su_env=self.env['ir.model'].sudo().env,
        ).handle({
            'op': 'action_open',
            'model': 'project.project',
            'action_id': project_action.id,
            'menu_id': project_menu.id,
            'scene_key': (
                'entry.smart_construction_core.menu_sc_project_project'
            ),
            'view_type': 'form',
            'render_profile': 'readonly',
            'client_type': 'web_pc',
            'accepted_contract_versions': ['2.7.x'],
            'client_contract_capabilities': list(
                WEB_CLIENT_CONTRACT_CAPABILITIES
            ),
            'delivery_profile': 'full',
            'context': {
                'company_id': company.id,
                'active_id': project.id,
            },
        })
        member_contract_result = (
            member_contract_result.to_legacy_dict()
            if hasattr(member_contract_result, 'to_legacy_dict')
            else member_contract_result
        )
        self.assertTrue(
            member_contract_result.get('ok', True),
            member_contract_result.get('error'),
        )
        member_contract_fields = set()
        pending_contract_nodes = list(
            member_contract_result['data']['layoutContract']['containerTree']
        )
        while pending_contract_nodes:
            node = pending_contract_nodes.pop()
            if node.get('type') == 'field':
                member_contract_fields.add(node.get('name'))
            pending_contract_nodes.extend(node.get('children') or [])
        self.assertTrue({
            'name',
            'project_code',
            'company_id',
            'lifecycle_state',
        }.issubset(member_contract_fields))
        self.assertFalse(
            member_contract_fields
            & (
                set(project_financial_fields)
                | project_derived_financial_fields
            )
        )

        # A professional role adds only its own capability set. Revocation
        # returns the user to the project-member boundary without changing the
        # member relation or project ownership.
        cost_member_assignment = assign_and_activate(
            product_roles['cost'],
            member_user,
        )
        member_user.invalidate_recordset()
        member_project.invalidate_recordset()
        member_boq_line.invalidate_recordset()
        self.assertEqual(
            member_project.read(['budget_total'])[0]['budget_total'],
            1250000.0,
        )
        self.assertIn(
            'cost_actual_pct',
            member_project.read(['cost_actual_pct'])[0],
        )
        self.assertEqual(
            member_boq_line.read(['price'])[0]['price'],
            125.0,
        )
        self.assertEqual(
            boq_version.with_user(member_user).with_context(
                allowed_company_ids=company.ids,
            ).read(['total_amount'])[0]['total_amount'],
            1500.0,
        )
        self.assertIn(
            'contract_amount',
            member_project.read(['contract_amount'])[0],
        )
        with self.assertRaises(AccessError):
            member_project.read(['funding_cap_amount'])
        cost_member_assignment.action_revoke()
        cost_member_assignment.invalidate_recordset()
        member_user.invalidate_recordset()
        member_project.invalidate_recordset()
        member_boq_line.invalidate_recordset()
        with self.assertRaises(AccessError):
            member_project.read(['budget_total'])
        with self.assertRaises(AccessError):
            member_project.read(['cost_actual_pct'])
        with self.assertRaises(AccessError):
            member_boq_line.read(['price'])
        self.assertEqual(
            member_boq_line.read(['quantity'])[0]['quantity'],
            12.0,
        )

        # The project manager remains the project amount-reading role.
        project_manager_project = project.with_user(project_target).with_context(
            allowed_company_ids=company.ids,
        )
        allowed_amount_values = project_manager_project.read(
            list(project_financial_fields)
            + sorted(project_derived_financial_fields)
        )[0]
        self.assertEqual(allowed_amount_values['budget_total'], 1250000.0)
        member_assignment.action_revoke()
        member_assignment.invalidate_recordset()

        authorizing_config_admin = make_user(
            'b03_authorizing_config_admin',
            [base_group, config_group],
        )
        independent_pm_assignment = Assignments.with_user(
            authorizing_config_admin
        ).with_context(
            allowed_company_ids=company.ids,
        ).create({
            'role_id': product_roles['pm'].id,
            'user_id': config_admin.id,
        })
        independent_pm_assignment.action_activate()
        independent_pm_assignment.invalidate_recordset()
        self.assertEqual(independent_pm_assignment.state, 'active')
        self.assertTrue(
            config_admin.has_group(
                'smart_construction_core.group_sc_cap_project_manager'
            )
        )
        independent_pm_assignment.action_revoke()
        independent_pm_assignment.invalidate_recordset()
        config_admin.invalidate_recordset()
        self.assertEqual(independent_pm_assignment.state, 'revoked')
        self.assertFalse(
            config_admin.has_group(
                'smart_construction_core.group_sc_cap_project_manager'
            )
        )
        self.assertTrue(config_admin.has_group(
            'smart_construction_core.group_sc_cap_business_config_admin'
        ))

        # B02-03: self-granting through the ordinary enterprise flow is denied.
        config_admin.sc_runtime_user_managed = True
        self_assignment = Assignments.with_user(config_admin).with_context(
            allowed_company_ids=company.ids
        ).create({
            'role_id': product_roles['cost'].id,
            'user_id': config_admin.id,
        })
        with self.assertRaisesRegex(AccessError, '本人增加业务授权'):
            self_assignment.action_activate()
        self.assertEqual(self_assignment.state, 'draft')

        # Platform, experience, controlled compatibility and temporary
        # finance identities stay outside the enterprise product-role list.
        for role_code in (
            'system_admin',
            'experience',
            'business_full',
            'temporary_finance',
        ):
            with self.subTest(controlled_role=role_code):
                self.assertNotIn(role_code, product_roles)
        for role_code in ('system_admin', 'experience', 'business_full'):
            with self.subTest(reserved_role=role_code):
                with self.assertRaisesRegex(ValidationError, '产品默认角色'):
                    Roles.create({
                        'name': 'Controlled identity probe',
                        'code': role_code,
                        'company_id': company.id,
                    })

        # B02-07: a role owned by another enterprise cannot be assigned.
        other_company = self.env['res.company'].sudo().create({
            'name': 'B02 foreign enterprise',
        })
        foreign_role = Roles.with_company(other_company).create({
            'name': 'Foreign role',
            'code': 'b02_foreign_role',
            'company_id': other_company.id,
        })
        foreign_version = Versions.with_company(other_company).create({
            'role_id': foreign_role.id,
            'capability_group_line_ids': [(0, 0, {
                'group_xmlid': (
                    'smart_construction_core.group_sc_cap_project_read'
                ),
            })],
        })
        foreign_version.action_publish()
        with self.assertRaises(AccessError):
            Assignments.with_user(config_admin).with_context(
                allowed_company_ids=company.ids
            ).create({
                'role_id': foreign_role.id,
                'user_id': finance_target.id,
            })

        # B02-08: one invalid self target rejects the entire batch.
        batch_role = product_roles['accounting']
        valid_batch_assignment = Assignments.with_user(config_admin).with_context(
            allowed_company_ids=company.ids
        ).create({
            'role_id': batch_role.id,
            'user_id': project_target.id,
        })
        invalid_batch_assignment = Assignments.with_user(config_admin).with_context(
            allowed_company_ids=company.ids
        ).create({
            'role_id': batch_role.id,
            'user_id': config_admin.id,
        })
        invalid_batch = self.env['sc.business.role.change'].with_user(
            config_admin
        ).with_context(allowed_company_ids=company.ids).create({
            'name': 'B02 mixed invalid batch',
            'role_id': batch_role.id,
            'operation': 'grant',
            'assignment_ids': [(6, 0, (
                valid_batch_assignment | invalid_batch_assignment
            ).ids)],
        })
        with self.assertRaisesRegex(AccessError, '本人增加业务授权'):
            invalid_batch.action_preview()
        self.assertEqual(invalid_batch.state, 'draft')
        self.assertEqual(valid_batch_assignment.state, 'draft')
        self.assertEqual(invalid_batch_assignment.state, 'draft')

        # R2/B02-04: company scope and operation strategy must be compared as
        # one combination. A user may already have direct work in A and joint
        # work in B; adding joint work in A is an expansion even when both
        # aggregate sets are unchanged.
        from odoo.addons.smart_core.tests.platform_company_test_support import (
            license_multi_company,
        )

        second_company = self.env['res.company'].sudo().create({
            'name': 'B02 secondary enterprise',
        })
        maintenance_secret = 'e' * 64
        with patch.dict(os.environ, {
            'SC_TENANT_PAYLOAD_MAINTENANCE_CAPABILITY': maintenance_secret,
        }):
            secondary_registration = self.env[
                'sc.tenant.company.registration'
            ].with_user(SUPERUSER_ID).with_context(
                sc_tenant_payload_import=True,
                sc_tenant_payload_maintenance_capability=maintenance_secret,
            ).create({
                'tenant_key': 'b02-secondary-enterprise',
                'company_id': second_company.id,
                'source_module': 'scenario_direct_entry_test',
                'source_external_key': 'b02-secondary-enterprise',
            })
        self.assertEqual(
            secondary_registration.data_purpose,
            'customer',
        )
        license_multi_company(self.env, company | second_company)
        config_admin.sudo().write({
            'company_ids': [(4, second_company.id)],
        })

        def scoped_role(code, name, versions):
            role = Roles.create({
                'name': name,
                'code': code,
                'company_id': (
                    second_company.id
                    if code.endswith('_joint')
                    else company.id
                ),
            })
            published = []
            for description, strategy in versions:
                version = Versions.create({
                    'role_id': role.id,
                    'description': description,
                    'company_scope_mode': 'role_company',
                    'operation_strategy_scope': strategy,
                    'capability_group_line_ids': [(0, 0, {
                        'group_xmlid': (
                            'smart_construction_core.'
                            'group_sc_cap_contact_manager'
                        ),
                    })],
                })
                version.action_publish()
                published.append(version)
            return role, published

        def activate_scope_assignment(user, role, version):
            assignment = Assignments.with_user(config_admin).with_context(
                allowed_company_ids=(company | second_company).ids
            ).create({
                'role_id': role.id,
                'version_id': version.id,
                'user_id': user.id,
            })
            assignment._apply_activation()
            assignment.invalidate_recordset()
            self.assertEqual(assignment.state, 'active')
            return assignment

        direct_role, direct_versions = scoped_role(
            'b02_scoped_direct',
            'B02 scoped direct role',
            [
                ('Direct projects in A', 'direct'),
                ('All operation strategies in A', 'all'),
            ],
        )
        joint_role, joint_versions = scoped_role(
            'b02_scoped_joint',
            'B02 scoped joint role',
            [
                ('Joint projects in B', 'joint'),
                ('Joint projects in B unchanged', 'joint'),
            ],
        )
        self_scope_assignment = activate_scope_assignment(
            config_admin,
            direct_role,
            direct_versions[0],
        )
        self_joint_assignment = activate_scope_assignment(
            config_admin,
            joint_role,
            joint_versions[0],
        )
        before_scope = config_admin.sudo()._sc_business_role_effective_scope()
        self.assertEqual(
            before_scope['company_operation_strategies'][str(company.id)],
            ['direct'],
        )
        self.assertEqual(
            before_scope['company_operation_strategies'][str(second_company.id)],
            ['joint'],
        )
        after_scope = config_admin.sudo()._sc_business_role_effective_scope({
            self_scope_assignment.id: direct_versions[1],
        })
        self.assertEqual(
            set(after_scope['operation_strategies']),
            set(before_scope['operation_strategies']),
        )
        self.assertEqual(
            set(after_scope['company_operation_strategies'][str(company.id)])
            - set(before_scope['company_operation_strategies'][str(company.id)]),
            {'joint'},
        )
        self.assertEqual(
            after_scope['company_operation_strategies'][str(second_company.id)],
            ['joint'],
        )
        self_scope_batch = self.env['sc.business.role.change'].with_user(
            config_admin
        ).with_context(
            allowed_company_ids=(company | second_company).ids
        ).create({
            'name': 'B02 self company-operation scope expansion',
            'role_id': direct_role.id,
            'operation': 'migrate',
            'assignment_ids': [(6, 0, self_scope_assignment.ids)],
        })
        with self.assertRaisesRegex(AccessError, '新增权限或数据范围'):
            self_scope_batch.action_preview()
        self.assertEqual(self_scope_batch.state, 'draft')
        self.assertEqual(
            self_scope_assignment.version_id,
            direct_versions[0],
        )

        # The same combined change is valid when another enterprise user makes
        # the assignment adjustment for a different user.
        for user in (scope_target, shrink_target):
            user.sudo().write({
                'company_ids': [(4, second_company.id)],
            })
        other_direct_assignment = activate_scope_assignment(
            scope_target,
            direct_role,
            direct_versions[0],
        )
        other_joint_assignment = activate_scope_assignment(
            scope_target,
            joint_role,
            joint_versions[0],
        )
        other_scope_batch = self.env['sc.business.role.change'].with_user(
            config_admin
        ).with_context(
            allowed_company_ids=(company | second_company).ids
        ).create({
            'name': 'B02 other-user company-operation adjustment',
            'role_id': direct_role.id,
            'operation': 'migrate',
            'assignment_ids': [(6, 0, other_direct_assignment.ids)],
        })
        other_scope_batch.action_preview()
        self.assertEqual(other_scope_batch.state, 'preview')
        other_scope_batch.action_execute()
        other_direct_assignment.invalidate_recordset()
        other_joint_assignment.invalidate_recordset()
        self.assertEqual(
            other_direct_assignment.version_id,
            direct_versions[1],
        )
        self.assertEqual(other_joint_assignment.state, 'active')
        self.assertEqual(
            scope_target.sudo()._sc_business_role_effective_scope()[
                'company_operation_strategies'
            ],
            {
                str(company.id): ['direct', 'joint'],
                str(second_company.id): ['joint'],
            },
        )

        # A version change with the same company-operation mapping is not an
        # expansion even when it creates a new published version.
        same_scope_batch = self.env['sc.business.role.change'].with_user(
            config_admin
        ).with_context(
            allowed_company_ids=(company | second_company).ids
        ).create({
            'name': 'B02 self unchanged company-operation adjustment',
            'role_id': joint_role.id,
            'operation': 'migrate',
            'assignment_ids': [(6, 0, self_joint_assignment.ids)],
        })
        same_scope_batch.action_preview()
        self.assertEqual(same_scope_batch.state, 'preview')
        same_scope_batch.action_cancel()

        # A legitimate shrink remains available and does not disturb another
        # active role source.
        shrink_role, shrink_versions = scoped_role(
            'b02_scoped_shrink',
            'B02 shrinkable scope role',
            [
                ('All operation strategies', 'all'),
                ('Direct projects only', 'direct'),
            ],
        )
        shrink_assignment = activate_scope_assignment(
            shrink_target,
            shrink_role,
            shrink_versions[0],
        )
        retained_assignment = activate_scope_assignment(
            shrink_target,
            joint_role,
            joint_versions[0],
        )
        shrink_batch = self.env['sc.business.role.change'].with_user(
            config_admin
        ).with_context(
            allowed_company_ids=(company | second_company).ids
        ).create({
            'name': 'B02 legitimate company-operation shrink',
            'role_id': shrink_role.id,
            'operation': 'migrate',
            'assignment_ids': [(6, 0, shrink_assignment.ids)],
        })
        shrink_batch.action_preview()
        self.assertEqual(shrink_batch.state, 'preview')
        shrink_batch.action_execute()
        shrink_assignment.invalidate_recordset()
        retained_assignment.invalidate_recordset()
        self.assertEqual(shrink_assignment.version_id, shrink_versions[1])
        self.assertEqual(retained_assignment.state, 'active')
        self.assertIn(
            retained_assignment._source(),
            shrink_target.sudo().sc_group_authority_state['sources'],
        )

        # B02-11: a valid custom business role can be published and assigned.
        custom_role = Roles.create({
            'name': 'B02 contact manager',
            'code': 'b02_contact_manager',
            'company_id': company.id,
        })
        custom_version = Versions.create({
            'role_id': custom_role.id,
            'capability_group_line_ids': [(0, 0, {
                'group_xmlid': (
                    'smart_construction_core.group_sc_cap_contact_manager'
                ),
            })],
        })
        custom_version.action_publish()
        custom_assignment = assign_and_activate(custom_role, project_target)

        # B02-10: revoking one source keeps the other role and base identity.
        custom_assignment.action_revoke()
        project_assignment.invalidate_recordset()
        self.assertEqual(custom_assignment.state, 'revoked')
        self.assertEqual(project_assignment.state, 'active')
        self.assertTrue(
            project_target.has_group(
                'smart_construction_core.group_sc_cap_project_manager'
            )
        )
        self.assertTrue(project_target.has_group('base.group_user'))
        self.assertFalse(
            project_target.has_group(
                'smart_construction_core.group_sc_cap_contact_manager'
            )
        )

        # The user import template reuses the governed native import path and
        # never preloads identities, groups, roles, or passwords into product
        # data. The rows below exist only inside this disposable test.
        user_template_path = (
            Path(__file__).resolve().parents[1]
            / 'static/csv/sc_user_import_template.csv'
        )
        with user_template_path.open(encoding='utf-8', newline='') as handle:
            user_template_rows = list(csv.reader(handle))
        self.assertEqual(
            user_template_rows,
            [[
                'login',
                'name',
                'email',
                'phone',
                'active',
                'lang',
                'tz',
            ]],
        )
        self.assertEqual(Users.get_import_templates(), [{
            'label': '建筑企业用户账号批量导入模板',
            'template': (
                '/smart_construction_core/static/csv/'
                'sc_user_import_template.csv'
            ),
        }])
        department = self.env['hr.department'].with_user(config_admin).create({
            'name': 'B02 工程管理部',
            'company_id': company.id,
        })
        job_template_path = (
            Path(__file__).resolve().parents[1]
            / 'data/import_templates/sc_job_reference_template.csv'
        )
        with job_template_path.open(encoding='utf-8', newline='') as handle:
            standard_job_row = next(
                row for row in csv.DictReader(handle)
                if row['sc_job_code'] == 'PM-001'
            )
        standard_job = self.env['hr.job'].with_user(config_admin).create({
            'company_id': company.id,
            'sc_job_code': standard_job_row['sc_job_code'],
            'name': standard_job_row['name'],
            'sc_responsibility': standard_job_row['sc_responsibility'],
            'sc_qualification': standard_job_row['sc_qualification'],
        })
        import_rows = [
            [
                'b02_import_user_one',
                'B02 Import User One',
                'b02_import_user_one@example.invalid',
                'synthetic-phone-1',
                '1',
                'zh_CN',
                'Asia/Shanghai',
            ],
            [
                'b02_import_user_two',
                'B02 Import User Two',
                'b02_import_user_two@example.invalid',
                'synthetic-phone-2',
                '1',
                'zh_CN',
                'Asia/Shanghai',
            ],
        ]
        buffer = io.StringIO(newline='')
        writer = csv.writer(buffer, lineterminator='\n')
        writer.writerows([user_template_rows[0], *import_rows])
        import_content = buffer.getvalue().encode('utf-8')
        import_env = self.env['res.users'].with_user(
            config_admin
        ).with_context(
            allowed_company_ids=company.ids,
            sc_runtime_user_management=True,
            sc_default_initial_password='B02-import-initial-password',
        ).env

        def import_users(key):
            result = ApiDataImportHandler(
                env=import_env,
                su_env=self.env,
                context={'allowed_company_ids': company.ids},
                payload={'params': {
                    'model': 'res.users',
                    'phase': 'execute',
                    'file_name': user_template_path.name,
                    'file_type': 'text/csv',
                    'file': base64.b64encode(import_content).decode(),
                    'fields': user_template_rows[0],
                    'columns': user_template_rows[0],
                    'has_headers': True,
                    'idempotency_key': key,
                    'request_id': key,
                }},
            ).handle()
            self.assertTrue(result.get('ok'), result)
            return result

        imported_users_result = import_users(
            'import:v2:init-data-04b-02-user-template'
        )
        self.assertTrue(imported_users_result['data']['valid'])
        self.assertEqual(imported_users_result['data']['imported_count'], 2)
        imported_users = Users.browse(imported_users_result['data']['ids'])
        self.assertEqual(set(imported_users.mapped('company_id')), {company})
        self.assertEqual(
            set(imported_users.mapped('login')),
            {'b02_import_user_one', 'b02_import_user_two'},
        )
        self.assertEqual(
            set(imported_users.mapped('phone')),
            {'synthetic-phone-1', 'synthetic-phone-2'},
        )
        self.assertFalse(
            self.env['sc.user.role.assignment'].sudo().search([
                ('user_id', 'in', imported_users.ids),
            ])
        )
        import_env.flush_all()
        self.env.flush_all()
        self.assertFalse(self.env['hr.employee'].sudo().with_context(
            active_test=False
        ).search([
            ('user_id', 'in', imported_users.ids),
            ('company_id', '=', company.id),
        ]))
        employee_user = imported_users[0].with_user(config_admin)
        employee_user.action_sc_ensure_employee_profile()
        employee_user.write({
            'sc_personnel_department_id': department.id,
            'sc_personnel_job_id': standard_job.id,
            'sc_personnel_active': True,
        })
        import_env.flush_all()
        self.env.flush_all()
        employee = self.env['hr.employee'].sudo().with_context(
            active_test=False,
        ).search([
            ('user_id', '=', imported_users[0].id),
            ('company_id', '=', company.id),
        ], limit=1)
        self.assertTrue(employee)
        self.assertEqual(employee.user_id, imported_users[0])
        self.assertEqual(employee.company_id, company)
        self.assertEqual(employee.department_id, department)
        self.assertEqual(employee.job_id, standard_job)
        account_action = self.env.ref(
            'smart_construction_core.action_sc_runtime_user_management'
        )
        employee_action = self.env.ref(
            'smart_construction_core.action_sc_employee_management'
        )
        self.assertEqual(account_action.name, '用户账号')
        self.assertEqual(account_action.res_model, 'res.users')
        self.assertNotEqual(
            account_action.view_ids.mapped('view_id'),
            employee_action.view_ids.mapped('view_id'),
        )
        self.assertEqual(employee_action.name, '员工档案')
        self.assertEqual(employee_action.res_model, 'res.users')
        account_form = self.env.ref(
            'smart_construction_core.view_sc_runtime_user_form'
        ).arch_db
        employee_form = self.env.ref(
            'smart_construction_core.view_sc_employee_form'
        ).arch_db
        employee_tree = self.env.ref(
            'smart_construction_core.view_sc_employee_tree'
        ).arch_db
        self.assertIn('create="0"', employee_tree)
        self.assertIn('create="0"', employee_form)
        for field_name in (
            'employee_id',
            'sc_personnel_department_id',
            'sc_personnel_job_id',
            'sc_personnel_active',
            'sc_profile_document_ids',
        ):
            self.assertNotIn('name="%s"' % field_name, account_form)
            self.assertIn('name="%s"' % field_name, employee_form)
        with self.assertRaises(AccessError):
            employee.with_user(config_admin).unlink()
        privileged = self.env['res.groups'].sudo().browse([
            self.env.ref('base.group_system').id,
            self.env.ref('smart_core.group_smart_core_admin').id,
            config_group.id,
        ])
        self.assertFalse(imported_users.filtered(
            lambda user: bool(user.groups_id & privileged)
        ))
        replay_users_result = import_users(
            'import:v2:init-data-04b-02-user-template'
        )
        self.assertTrue(replay_users_result['data']['idempotent_replay'])
        duplicate_users_result = import_users(
            'import:v2:init-data-04b-02-user-template-duplicate'
        )
        self.assertFalse(duplicate_users_result['data']['valid'])
        self.assertEqual(duplicate_users_result['data']['imported_count'], 0)
        self.assertEqual(
            Users.search_count([('login', '=like', 'b02_import_user_%')]),
            2,
        )

        # B02-09: approval completion rechecks the initiator's authority.
        self.env['sc.approval.policy'].sudo().create({
            'name': 'B02 role assignment review',
            'code': 'b02_role_assignment_review',
            'target_model': 'sc.business.role.change',
            'company_id': company.id,
            'approval_required': True,
            'mode': 'single',
            'step_ids': [(0, 0, {
                'name': 'Independent finance reviewer',
                'sequence': 1,
                'approval_scope_key': 'finance_manager',
            })],
        })
        review_role = product_roles['accounting']
        review_assignment = Assignments.with_user(config_admin).with_context(
            allowed_company_ids=company.ids
        ).create({
            'role_id': review_role.id,
            'user_id': finance_target.id,
        })
        activation = review_assignment.action_activate()
        review_batch = self.env['sc.business.role.change'].browse(
            activation['res_id']
        ).with_user(config_admin).with_context(
            allowed_company_ids=company.ids
        )
        self.assertTrue(review_batch.review_ids)
        config_admin.sudo().write({'groups_id': [(3, config_group.id)]})
        config_admin.invalidate_recordset()
        review_batch.with_user(reviewer).with_context(
            allowed_company_ids=company.ids
        ).validate_tier()
        review_batch.sudo().invalidate_recordset()
        review_assignment.sudo().invalidate_recordset()
        self.assertEqual(review_batch.sudo().state, 'failed')
        self.assertEqual(review_assignment.sudo().state, 'draft')

    def _payment_execution_contract(self, env, execution, render_profile='edit'):
        result = UiContractV2Handler(
            env,
            su_env=env['ir.model'].sudo().env,
        ).handle({
            'op': 'model',
            'model': execution._name,
            'record_id': execution.id,
            'view_type': 'form',
            'render_profile': render_profile,
            'client_type': 'web_pc',
            'accepted_contract_versions': ['2.7.x'],
            'client_contract_capabilities': list(WEB_CLIENT_CONTRACT_CAPABILITIES),
            'delivery_profile': 'full',
        })
        result = result.to_legacy_dict() if hasattr(result, 'to_legacy_dict') else result
        self.assertTrue(result.get('ok', True), result.get('error'))
        return result['data']

    def _payment_execution_submit_status(self, contract):
        identities = {
            row.get('backendIdentity')
            for row in contract['actionContract']['actionRuleList']
            if (row.get('button') or {}).get('name') == 'action_confirm'
        }
        self.assertTrue(identities)
        statuses = [
            row for row in contract['statusContract']['buttonStatus']
            if row.get('backendIdentity') in identities
        ]
        self.assertTrue(statuses)
        return statuses

    def _assert_payment_execution_without_method_does_not_block_submit(self):
        project = self.env['project.project'].create({
            'name': 'Gate payment method project',
            'company_id': self.env.company.id,
        })
        partner = self.env['res.partner'].create({
            'name': 'Gate payment method partner',
            'supplier_rank': 1,
            'sc_account_name': 'Gate payment method payee',
            'sc_bank_name': 'Gate payment bank',
            'sc_bank_account': 'GATE-PAYEE-ACCOUNT',
        })
        contract = self.env['construction.contract'].create({
            'subject': 'Gate payment method contract',
            'type': 'in',
            'project_id': project.id,
            'partner_id': partner.id,
        })

        def execution_for(name, payer_name='', payer_account=''):
            request = self.env['payment.request'].create({
                'type': 'pay',
                'project_id': project.id,
                'partner_id': partner.id,
                'contract_id': contract.id,
                'amount': 100,
                'payer_unit': payer_name,
                'legacy_payment_account_no': payer_account,
            })
            self.env.cr.execute(
                'UPDATE payment_request SET state = %s, validation_status = %s WHERE id = %s',
                ('approved', 'validated', request.id),
            )
            request.invalidate_recordset()
            execution = self.env['sc.payment.execution'].create({
                'payment_request_id': request.id,
                'name': name,
            })
            return execution

        manual = execution_for('GATE-MANUAL-METHOD')
        manual.write({
            'payment_account_name': 'Gate manual payer',
            'payment_bank_name': 'Gate manual bank',
            'payment_account_no': 'GATE-MANUAL-PAYER',
            'payment_method': False,
            'note': 'draft save remains available',
        })
        manual_contract = self._payment_execution_contract(self.env, manual)
        method_status = next(
            row for row in manual_contract['statusContract']['widgetStatus']
            if str(row.get('widgetId') or '').startswith('field.payment_method.occ.')
        )
        self.assertIs(method_status.get('required'), False)
        manual_statuses = self._payment_execution_submit_status(manual_contract)
        self.assertTrue(any(
            row.get('visible') is True and row.get('disabled') is False
            for row in manual_statuses
        ))
        self.assertTrue(all(
            row.get('reasonCode') != 'PAYMENT_EXECUTION_MISSING_PAYMENT_METHOD'
            for row in manual_statuses
        ))
        manual.action_confirm()
        self.assertNotEqual(manual.state, 'draft')

        snapshot = execution_for(
            'GATE-SNAPSHOT-METHOD',
            payer_name='Gate snapshot payer',
            payer_account='GATE-SNAPSHOT-PAYER',
        )
        snapshot_contract = self._payment_execution_contract(self.env, snapshot)
        snapshot_statuses = self._payment_execution_submit_status(snapshot_contract)
        self.assertTrue(any(
            row.get('visible') is True and row.get('disabled') is False
            for row in snapshot_statuses
        ))
        snapshot.action_confirm()
        return {
            'manual_account_without_method_submits': 'matched',
            'draft_save_preserved': 'matched',
            'snapshot_account_submits_without_method': 'matched',
        }

    def _ensure_published_scenario_fixture(self):
        from hashlib import sha256
        from json import dumps

        from odoo.addons.smart_core.delivery.product_scene_composition import compose_product_policy

        snapshots = self.env["sc.edition.release.snapshot"].sudo()
        if snapshots.search_count([
            ("product_key", "=", "construction.standard"), ("state", "=", "released"), ("is_active", "=", True),
        ]):
            return
        product = self.env["sc.product.policy"].sudo().search([("product_key", "=", "construction.standard")], limit=1)
        policy = compose_product_policy(self.env, product.to_runtime_dict())
        serialized = dumps(policy, ensure_ascii=False, sort_keys=True, default=str, separators=(",", ":"))
        self.env["ir.config_parameter"].sudo().set_param("smart_core.platform_release_db", self.env.cr.dbname)
        snapshots.create({
            "product_key": product.product_key, "base_product_key": "construction",
            "edition_key": "standard", "version": "scenario-fact-closure-test",
            "state": "released", "is_active": True, "source_policy_id": product.id,
            "snapshot_json": {"policy_snapshot_schema": "maintained_product_policy.v1",
                              "policy": policy, "policy_sha256": sha256(serialized.encode()).hexdigest()},
        })

    def test_project_intake_native_authority_avoids_parent_page(self):
        import logging
        from odoo.addons.smart_core.core.native_onchange_spec import build_native_onchange_spec
        from odoo.addons.smart_core.handlers.api_onchange import ApiOnchangeHandler

        self._ensure_published_scenario_fixture()
        menu = self.env.ref("smart_construction_core.menu_sc_project_initiation")
        actor = self.env["res.users"].with_context(no_reset_password=True).create({
            "name": "Project intake control",
            "login": "project-intake-control-local-test",
            "company_id": self.env.company.id,
            "company_ids": [(6, 0, self.env.company.ids)],
            "groups_id": [(6, 0, [self.env.ref("base.group_user").id,
                                  self.env.ref("smart_construction_core.group_sc_role_project_manager").id])],
        })
        env = menu.with_user(actor).with_context(allowed_company_ids=actor.company_ids.ids).env
        model = env["project.project"]
        handler = UiContractV2Handler(env, su_env=self.env)
        result = handler.handle({"source_type": "scene_contract",
            "scene_key": "entry.smart_construction_core.menu_sc_project_initiation",
            "client_type": "web_pc", "accepted_contract_versions": ["2.7.x"],
            "client_contract_capabilities": list(WEB_CLIENT_CONTRACT_CAPABILITIES),
        })
        self.assertTrue(result.ok, result.error)
        contract = result.data
        view_id = contract["dataContract"]["dataMeta"]["sourceContext"]["formViewId"]
        form_context = contract["dataContract"]["dataMeta"]["sourceContext"].get("context", {})
        scope = {**form_context, "active_action_id": menu.action.id, "active_menu_id": menu.id}
        spec = build_native_onchange_spec(model.with_context(**scope), view_id)
        defaults = model.with_context(**scope).default_get(list(spec))
        onchange_rules = contract["actionContract"]["actionRuleList"]
        onchange_fields = {
            str(rule.get("sourceWidgetId") or rule.get("source_widget_id") or "").removeprefix("field.")
            for rule in onchange_rules
            if str(rule.get("dispatchMode") or rule.get("dispatch_mode") or "").startswith("server")
        }
        values = {key: value for key, value in defaults.items() if key in spec}
        changed = sorted(set(values) & onchange_fields)
        logging.getLogger(__name__).info(
            "NR09_PROJECT_CONTROL fields=%s defaults=%s rules=%s selected=%s",
            sorted(spec), sorted(values), sorted(onchange_fields), changed,
        )

        import json
        from collections import Counter
        from contextlib import ExitStack
        from time import perf_counter_ns
        from odoo.addons.smart_core.core import (
            draft_feedback, unified_page_contract_v2_assembler, unified_page_contract_v2_modifier_dependencies,
            unified_page_contract_v2_status, workflow_contract_injection,
        )
        from odoo.addons.smart_core.handlers import api_onchange, ui_contract_v2_authority, ui_contract_v2_projection
        from odoo.addons.smart_core.delivery import runtime_route_authority
        from odoo.addons.smart_core.security import intent_permission
        from odoo.addons.smart_core.handlers import ui_contract_v2
        from odoo.addons.smart_core.utils import extension_hooks

        stages = (
            (api_onchange, "build_native_onchange_spec"),
            (ApiOnchangeHandler, "_read_onchange_authorization"),
            (ui_contract_v2_authority, "resolve_form_operation_entry"),
            (ui_contract_v2_authority, "resolve_native_create_onchange_facts"),
            (ui_contract_v2, "authoritative_form_role_key"),
            (extension_hooks, "call_extension_hook_first"),
            (ui_contract_v2_authority, "form_has_input_policy"),
            (ui_contract_v2_authority, "resolve_form_write_fields"),
            (ui_contract_v2_projection, "resolve_form_draft_facts"),
            (ui_contract_v2_projection, "evaluate_form_draft_status"),
            (runtime_route_authority, "published_route_authority"),
            (intent_permission, "check_intent_target_permission"),
            (type(env["ui.business.config.contract"]), "_effective_view_orchestration_contracts"),
            (type(model), "get_view"),
            (type(model), "default_get"),
            (draft_feedback, "_native_layout"),
            (unified_page_contract_v2_assembler, "_normalize_native_layout_nodes"),
            (unified_page_contract_v2_assembler, "_append_standard_form_save_action"),
            (workflow_contract_injection, "inject_workflow_contract"),
            (unified_page_contract_v2_assembler, "project_workflow_action_semantics"),
            (unified_page_contract_v2_status, "build_status_contract_v2"),
            (unified_page_contract_v2_modifier_dependencies, "hydrate_final_modifier_dependencies"),
            (unified_page_contract_v2_assembler, "hydrate_final_layout_modifier_status"),
        )

        def stage_wrapper(owner, name, counts, timings):
            original = getattr(owner, name)
            depth = 0

            def measured(*args, **kwargs):
                nonlocal depth
                started = perf_counter_ns()
                depth += 1
                try:
                    return original(*args, **kwargs)
                finally:
                    depth -= 1
                    counts[name] += 1
                    if depth == 0:
                        timings[name] += (perf_counter_ns() - started) / 1e6

            return measured

        operation = {
            "model": model._name, "view_id": view_id, "context": scope,
            "values": values, "changed_fields": changed, "include_v2_patch": True,
        }
        for drafts in (values, {**values, "name": "Synthetic intake", "location": "Probe"}):
            for wants_patch in (False, True):
                request = {"params": {**operation, "values": drafts, "include_v2_patch": wants_patch}}
                start = perf_counter_ns()
                with patch.object(ui_contract_v2_authority, "resolve_native_create_onchange_facts", return_value=None):
                    legacy = ApiOnchangeHandler(env).handle(request)
                legacy_ms = (perf_counter_ns() - start) / 1e6
                self.assertTrue(legacy["ok"], legacy.get("error"))
                start = perf_counter_ns()
                counts, timings = Counter(), Counter()
                with ExitStack() as trace:
                    for owner, name in stages:
                        trace.enter_context(patch.object(owner, name, stage_wrapper(owner, name, counts, timings)))
                    full_authority = trace.enter_context(patch.object(
                        UiContractV2Handler, "project_onchange_authorization", side_effect=AssertionError(
                            "native Scene onchange unexpectedly rebuilt the full parent form",
                        ),
                    ))
                    scoped = ApiOnchangeHandler(env).handle(request)
                scoped_ms = (perf_counter_ns() - start) / 1e6
                logging.getLogger(__name__).info(
                    "NR13_PROJECT_ONCHANGE_STAGES=%s",
                    json.dumps({"calls": dict(counts), "inclusive_ms": dict(timings), "patch": wants_patch}, sort_keys=True),
                )
                self.assertEqual(counts["_native_layout"], 1)
                self.assertEqual(counts["authoritative_form_role_key"], 0)
                self.assertEqual(counts["get_view"], 2)
                logging.getLogger(__name__).info("NR09_PROJECT_ONCHANGE_SWITCH patch=%s full=%s legacy_ms=%s scoped_ms=%s",
                                                wants_patch, full_authority.call_count, legacy_ms, scoped_ms)
                full_authority.assert_not_called()
                self.assertTrue(scoped["ok"], scoped.get("error"))
                self.assertEqual(type(scoped["data"]["patch"]), type(legacy["data"]["patch"]))
                self.assertEqual(json.dumps(scoped["data"], sort_keys=True), json.dumps(legacy["data"], sort_keys=True))
                self.assertEqual(scoped.get("unified_page_patch_v2"), legacy.get("unified_page_patch_v2"))

        from odoo.exceptions import AccessError

        action = menu.action.sudo()
        original_context = action.context
        request = {"view_id": view_id, "context": scope, "action_id": action.id,
                   "menu_id": menu.id, "scene_key": "entry.smart_construction_core.menu_sc_project_initiation"}
        action.context = original_context.rstrip().removesuffix("}") + ", 'no_create': True}"
        try:
            with patch.object(ui_contract_v2_authority, "resolve_form_write_fields", wraps=ui_contract_v2_authority.resolve_form_write_fields) as save:
                denied = ui_contract_v2_authority.resolve_native_create_onchange_facts(model, request)
                save.assert_called_once()
                self.assertFalse(save.call_args.args[2]["actionContract"]["actionRuleList"])
            self.assertIsNone(denied, "disabled native Save must fall back to authoritative admission")
        finally:
            action.context = original_context

        with patch(
            "odoo.addons.smart_core.delivery.runtime_route_authority.published_route_authority",
            return_value={"principal_scope": {"company_id": env.company.id}},
        ), self.assertRaisesRegex(AccessError, "ONCHANGE_FORM_AUTHORITY_UNAVAILABLE"):
            ui_contract_v2_authority.resolve_native_create_onchange_facts(model, request)

    def _assert_installed_project_board_card_entry(self):
        from odoo.addons.smart_core.delivery.runtime_route_authority import (
            ROUTE_AUTHORITY_BUCKETS,
            published_native_scene_rows,
            published_route_authority,
        )
        from odoo.addons.smart_core.handlers.ui_contract_v2_authority import native_relation_scene_key

        self._ensure_published_scenario_fixture()
        menu = self.env.ref("smart_construction_core.menu_sc_project_kanban")
        action = menu.action
        self.assertEqual((menu.name, action.name), ("项目驾驶仓", "项目驾驶仓"))
        form = action.view_ids.filtered(lambda row: row.view_mode == "form").view_id
        self.assertEqual(form, self.env.ref("smart_construction_core.view_project_dashboard_readonly_form"))
        self.assertNotIn("edit", ast.literal_eval(action.context))

        def make_actor(login, group):
            return self.env["res.users"].with_context(no_reset_password=True).create({
                "name": login,
                "login": login,
                "company_id": self.env.company.id,
                "company_ids": [(6, 0, self.env.company.ids)],
                "groups_id": [(6, 0, [
                    self.env.ref("base.group_user").id,
                    self.env.ref(f"smart_construction_core.{group}").id,
                ])],
            })

        editor = make_actor("project-dashboard-editor", "group_sc_role_project_manager")
        config_admin = make_actor("project-dashboard-config-admin", "group_sc_role_business_admin")
        project = self.env[action.res_model].with_context(tracking_disable=True).create({
            "name": "Project dashboard contract fact", "user_id": editor.id,
            "company_id": editor.company_id.id, "operation_strategy": "direct",
            "privacy_visibility": "employees",
        })
        scene_key = native_relation_scene_key(project.with_user(editor).env, action.id, menu.id)
        params = {
            "source_type": "scene_contract",
            "scene_key": scene_key,
            "client_type": "web_pc",
            "accepted_contract_versions": ["2.7.x"],
            "client_contract_capabilities": list(WEB_CLIENT_CONTRACT_CAPABILITIES),
        }

        def read(actor, **options):
            env = project.with_user(actor).env
            result = UiContractV2Handler(env, su_env=env["ir.model"].sudo().env).handle({
                "params": {**params, **options},
            })
            if hasattr(result, "to_legacy_dict"):
                result = result.to_legacy_dict()
            self.assertTrue(result.get("ok", True), (actor.login, result.get("error")))
            return result["data"]

        editor_authority = published_route_authority(project.with_user(editor).env)
        config_authority = published_route_authority(project.with_user(config_admin).env)
        self.assertIn((menu.id, action.id), published_native_scene_rows(editor_authority, scene_key))
        self.assertFalse(published_native_scene_rows(config_authority, scene_key))

        board = read(editor)
        self.assertEqual(board["pageInfo"]["viewType"], "kanban")
        self.assertEqual(board["pageInfo"]["pageName"], menu.name)
        (card,) = [
            row for row in board["actionContract"]["actionRuleList"]
            if row.get("sourceWidgetId") == "page.row" and row.get("intent") in {"open", "open_scene"}
        ]
        self.assertIs(card.get("allowed"), True, card)
        self.assertIs(card.get("enabled"), True, card)
        target = card["target"]
        entry = target["record_entry"]
        self.assertEqual(entry["record_id"], "${id}")
        self.assertEqual(entry["entry_intent"], "open")
        self.assertIs(entry["model_write_authority"], True)
        self.assertEqual((entry["model"], entry["menu_id"], entry["action_id"]),
                         (action.res_model, menu.id, action.id))

        def assert_record_write(can_write):
            detail = read(
                editor,
                scene_key=target.get("scene_key") or board["sceneEnvelope"]["identity"]["key"],
                record_id=project.id,
                render_profile="edit",
            )
            self.assertEqual(detail["pageInfo"]["viewType"], "form")
            self.assertEqual(detail["dataContract"]["mainData"]["id"], project.id)
            self.assertEqual(detail["dataContract"]["dataMeta"]["sourceContext"]["formViewId"], form.id)
            status = detail["statusContract"]["globalStatus"]
            self.assertIs(status["entryCapabilities"]["write"], True)
            self.assertIs(status["effectiveRecordCapabilities"]["write"], can_write)
            self.assertEqual(status["pageAuth"], "edit" if can_write else "read")

        message = self.env["mail.message"].create({
            "model": project._name,
            "res_id": project.id,
            "message_type": "notification",
            "body": "Project notification source fact",
        })
        notification = self.env["mail.notification"].create({
            "mail_message_id": message.id,
            "res_partner_id": editor.partner_id.id,
            "notification_type": "inbox",
            "notification_status": "sent",
            "is_read": False,
        }).with_user(editor)
        blocked_authority = dict(editor_authority)
        for bucket in ROUTE_AUTHORITY_BUCKETS:
            blocked_authority[bucket] = [
                {**row, "domain": [("id", "!=", project.id)]}
                if row.get("model") == project._name else row
                for row in editor_authority.get(bucket, [])
            ]
        with patch(
            "odoo.addons.smart_core.core.published_record_navigation.published_route_authority",
            return_value=blocked_authority,
        ):
            with self.assertRaises(AccessError):
                notification.action_sc_open_source()
        self.assertFalse(notification.is_read)

        notification_target = notification.action_sc_open_source()["entry_target"]
        self.assertTrue(notification.is_read)
        record_entry = notification_target["record_entry"]
        self.assertEqual((record_entry["model"], record_entry["record_id"]), (project._name, project.id))
        notification_scene = notification_target["scene_key"]
        self.assertIn(
            (record_entry.get("menu_id") or 0, record_entry["action_id"]),
            published_native_scene_rows(editor_authority, notification_scene),
        )
        notification_detail = read(editor, scene_key=notification_scene, record_id=project.id, render_profile="edit")
        self.assertEqual(notification_detail["pageInfo"]["viewType"], "form")
        self.assertEqual(notification_detail["dataContract"]["mainData"]["id"], project.id)

        assert_record_write(True)
        # Vary the record permission while keeping the actor, Action, View,
        # and requested render profile identical.
        self.env["ir.rule"].sudo().create({
            "name": "Project dashboard contract fact write restriction",
            "model_id": self.env["ir.model"]._get(action.res_model).id,
            "domain_force": repr([("id", "!=", project.id)]),
            "perm_read": False,
            "perm_write": True,
            "perm_create": False,
            "perm_unlink": False,
        })
        assert_record_write(False)

    def _assert_installed_labor_report_source_navigation(self):
        from odoo.addons.smart_core.handlers.execute_button import ExecuteButtonHandler
        from odoo.addons.smart_core.handlers.ui_contract_v2_authority import native_relation_scene_key

        self._ensure_published_scenario_fixture()
        company = self.env["sc.tenant.company.registration"]._create_non_customer_space(
            tenant_key="labor-report-source", purpose="test", company_name="Labor report source test",
        ).company_id
        actor = self.env["res.users"].with_context(no_reset_password=True).create({
            "name": "Labor report project manager",
            "login": "labor-report-project-manager",
            "company_id": company.id,
            "company_ids": [(6, 0, company.ids)],
            "groups_id": [(6, 0, [self.env.ref(xmlid).id for xmlid in (
                "base.group_user",
                "smart_core.group_smart_core_non_customer_data_user",
                "smart_construction_core.group_sc_role_project_manager",
                "smart_construction_core.group_sc_cap_labor_user",
                "smart_construction_core.group_sc_cap_subcontract_user",
            )])],
        })
        fixture_env = self.env(context={**self.env.context, "allowed_company_ids": company.ids})
        project = fixture_env["project.project"].create({
            "name": "Labor report fact project", "company_id": company.id, "user_id": actor.id,
            "operation_strategy": "direct", "privacy_visibility": "employees",
        })
        partner = fixture_env["res.partner"].create({"name": "Labor report contractor"})
        usage = fixture_env["sc.labor.usage"].create({
            "project_id": project.id, "usage_type": "casual", "labor_team": "Timber team",
            "work_content": "Formwork", "worker_qty": 2, "work_hours": 8, "price_unit": 50,
        })
        register = fixture_env["sc.subcontract.register"].create({
            "project_id": project.id, "subcontractor_id": partner.id, "subcontract_scope": "Formwork",
            "line_ids": [(0, 0, {"work_scope": "Formwork", "contract_qty": 1, "registered_amount": 1200})],
        })
        settlement = fixture_env["sc.subcontract.settlement"].create({
            "project_id": project.id, "subcontractor_id": partner.id,
            "line_ids": [(0, 0, {"work_scope": "Formwork", "qty": 1, "unit_price": 900})],
        })
        fixture_env.flush_all()
        report = fixture_env["sc.labor.subcontract.report"].with_user(actor)
        env = report.env
        menu = env.ref("smart_construction_core.menu_sc_product_labor_subcontract_report_v1")
        action_id = menu.action.id
        report_scene = native_relation_scene_key(env, action_id, menu.id)

        def read_form(scene_key, record_id):
            result = UiContractV2Handler(env, su_env=env["ir.model"].sudo().env).handle({
                "params": {
                    "source_type": "scene_contract", "scene_key": scene_key,
                    "record_id": record_id, "render_profile": "readonly", "client_type": "web_pc",
                    "accepted_contract_versions": ["2.7.x"],
                    "client_contract_capabilities": list(WEB_CLIENT_CONTRACT_CAPABILITIES),
                },
            })
            if hasattr(result, "to_legacy_dict"):
                result = result.to_legacy_dict()
            self.assertTrue(result.get("ok", True), (scene_key, result.get("error")))
            self.assertEqual(result["data"]["pageInfo"]["viewType"], "form")
            self.assertEqual(result["data"]["dataContract"]["mainData"]["id"], record_id)
            return result["data"]

        for record, source_menu, measure, expected in (
            (usage, "menu_sc_product_labor_cost_v1", "labor_amount", 800),
            (register, "menu_sc_product_subcontract_cost_v1", "subcontract_registered_amount", 1200),
            (settlement, "menu_sc_subcontract_settlement", "subcontract_settled_amount", 900),
        ):
            with self.subTest(source=record._name):
                row = report.search([("source_model", "=", record._name), ("source_res_id", "=", record.id)])
                self.assertEqual(len(row), 1)
                data = read_form(report_scene, row.id)
                self.assertEqual(data["dataContract"]["mainData"][measure], expected)
                [rule] = [
                    rule for rule in data["actionContract"]["actionRuleList"]
                    if (rule.get("button") or {}).get("name") == "action_open_source"
                ]
                result = ExecuteButtonHandler(env).run(payload={
                    "meta": {"scene_key": report_scene, "action_id": action_id, "menu_id": menu.id},
                    "params": {"model": report._name, "res_id": row.id, "button": {
                        "name": "action_open_source", "type": "object", "execution_scope": "record",
                        "action_id": rule["actionId"], "source_channel": rule["sourceChannel"],
                        "source_widget_id": rule["sourceWidgetId"], "backend_identity": rule["backendIdentity"],
                    }},
                })
                self.assertTrue(result.get("ok"), result)
                target = result["data"]["result"]["entry_target"]
                source_entry = target["record_entry"]
                destination = env.ref(f"smart_construction_core.{source_menu}")
                self.assertEqual(
                    (source_entry["model"], source_entry["record_id"], source_entry["menu_id"], source_entry["action_id"]),
                    (record._name, record.id, destination.id, destination.action.id),
                )
                read_form(target["scene_key"], record.id)

    def _assert_installed_office_asset_lifecycle(self):
        from odoo.addons.smart_core.delivery.runtime_route_authority import (
            published_native_scene_rows,
            published_route_authority,
        )
        from odoo.addons.smart_core.handlers.api_data import ApiDataHandler
        from odoo.addons.smart_core.handlers.execute_button import ExecuteButtonHandler

        self._ensure_published_scenario_fixture()
        company = self.env["sc.tenant.company.registration"]._create_non_customer_space(
            tenant_key="office-asset-release", purpose="test", company_name="Office asset test",
        ).company_id
        other_currency = self.env.ref("base.USD")
        if other_currency == self.env.company.currency_id:
            other_currency = self.env.ref("base.EUR")
        foreign_company = self.env["res.company"].create({
            "name": "Office asset other company", "currency_id": other_currency.id,
        })
        custodian, foreign_custodian = self.env["hr.employee"].create([
            {"name": "Office asset custodian", "company_id": company.id},
            {"name": "Other company custodian", "company_id": foreign_company.id},
        ])
        assets = self.env["sc.office.asset"].with_context(tracking_disable=True)
        asset, foreign_asset = assets.create([
            {"name": "Company laptop", "asset_code": "OFFICE-LAPTOP", "company_id": company.id,
             "custodian_id": custodian.id},
            {"name": "Other company laptop", "asset_code": "OFFICE-LAPTOP", "company_id": foreign_company.id},
        ])
        users = self.env["res.users"].with_context(no_reset_password=True)
        reader_groups = ("base.group_user", "smart_core.group_smart_core_non_customer_data_user")
        actors = {}
        for name, capability_group in (
            ("office-asset-manager", "group_sc_cap_config_admin"),
            ("office-config-admin", "group_sc_cap_business_config_admin"),
        ):
            actors[name] = users.create({
                "name": name, "login": name, "company_id": company.id,
                "company_ids": [(6, 0, company.ids)],
                "groups_id": [(6, 0, [self.env.ref(xmlid).id for xmlid in (
                    *reader_groups, f"smart_construction_core.{capability_group}",
                )])],
            })
        manager_env = self.env(
            user=actors["office-asset-manager"].id, su=False, context={"allowed_company_ids": company.ids},
        )
        config_env = self.env(
            user=actors["office-config-admin"].id, su=False, context={"allowed_company_ids": company.ids},
        )
        menu_xmlid = "smart_construction_core.menu_sc_product_office_asset_v1"
        menu = self.env.ref(menu_xmlid)
        action_id = menu.action.id
        scene_key = f"entry.{menu_xmlid}"
        self.assertIn((menu.id, action_id), published_native_scene_rows(published_route_authority(manager_env), scene_key))
        self.assertFalse(published_native_scene_rows(published_route_authority(config_env), scene_key))

        listing = ApiDataHandler(manager_env).run(payload={"params": {
            "op": "list", "model": asset._name, "fields": ["id", "asset_code"],
            "domain": [("id", "in", [asset.id, foreign_asset.id])],
        }})
        self.assertIsInstance(listing, tuple, listing)
        self.assertEqual([row["id"] for row in listing[0]["records"]], [asset.id])

        def read():
            result = UiContractV2Handler(manager_env, su_env=self.env["ir.model"].sudo().env).handle({
                "params": {
                    "source_type": "scene_contract", "scene_key": scene_key, "record_id": asset.id,
                    "render_profile": "edit", "client_type": "web_pc",
                    "accepted_contract_versions": ["2.7.x"],
                    "client_contract_capabilities": list(WEB_CLIENT_CONTRACT_CAPABILITIES),
                },
            })
            if hasattr(result, "to_legacy_dict"):
                result = result.to_legacy_dict()
            self.assertTrue(result.get("ok", True), result.get("error"))
            self.assertEqual(result["data"]["dataContract"]["mainData"]["id"], asset.id)
            return result["data"]

        for name, previous, expected in (
            ("action_assign", "available", "in_use"),
            ("action_return", "in_use", "available"),
        ):
            contract = read()
            self.assertEqual(contract["dataContract"]["mainData"]["status"], previous)
            [rule] = [
                rule for rule in contract["actionContract"]["actionRuleList"]
                if (rule.get("button") or {}).get("name") == name
            ]
            result = ExecuteButtonHandler(manager_env).run(payload={
                "meta": {"scene_key": scene_key, "action_id": action_id, "menu_id": menu.id},
                "params": {"model": asset._name, "res_id": asset.id, "button": {
                    "name": name, "type": "object", "execution_scope": "record",
                    "action_id": rule["actionId"], "source_channel": rule["sourceChannel"],
                    "source_widget_id": rule["sourceWidgetId"], "backend_identity": rule["backendIdentity"],
                }},
            })
            self.assertTrue(result.get("ok"), result)
            self.assertEqual(asset.status, expected)

        self.assertFalse(asset.custodian_id)
        with self.assertRaises(UserError), self.env.cr.savepoint():
            manager_env[asset._name].browse(asset.id).write({"custodian_id": foreign_custodian.id})
        self.assertFalse(asset.custodian_id)
        self.assertEqual(read()["dataContract"]["mainData"]["status"], "available")
        self._assert_installed_social_fund_scope(manager_env, config_env, foreign_company)
        self._assert_installed_policy_document_scope(manager_env, config_env, foreign_company)

    def _assert_installed_policy_document_scope(self, manager_env, config_env, foreign_company):
        from odoo.addons.smart_core.delivery.runtime_route_authority import (
            published_native_scene_rows,
            published_route_authority,
        )
        from odoo.addons.smart_core.handlers.api_data import ApiDataHandler

        documents = manager_env["sc.document.admin.document"]
        policy = documents.create({
            "fact_type": "policy_document", "document_title": "Synthetic operating procedure",
            "policy_version": "V1",
        })
        archive = self.env[documents._name].create({
            "fact_type": "company_document_archive", "company_id": manager_env.company.id,
            "document_title": "Synthetic company archive",
        })
        foreign = self.env[documents._name].create({
            "fact_type": "policy_document", "company_id": foreign_company.id,
            "document_title": "Synthetic foreign policy",
        })
        self.assertEqual(policy.company_id.id, manager_env.company.id)
        self.assertEqual(policy.currency_id, manager_env.company.currency_id)
        self.assertNotEqual(foreign_company.currency_id, self.env.company.currency_id)
        self.assertEqual(foreign.currency_id, foreign_company.currency_id)
        self.assertFalse(policy.project_id)
        listing = ApiDataHandler(manager_env).run(payload={"params": {
            "op": "list", "model": documents._name, "fields": ["id", "fact_type"],
            "domain": [("id", "in", [policy.id, archive.id, foreign.id])],
        }})
        self.assertIsInstance(listing, tuple, listing)
        self.assertEqual([row["id"] for row in listing[0]["records"]], [policy.id])

        with self.assertRaises(AccessError), self.env.cr.savepoint():
            policy.write({"fact_type": "company_document_archive"})
        self.assertEqual(policy.fact_type, "policy_document")
        menu_xmlid = "smart_construction_core.menu_sc_product_policy_document_v1"
        menu = self.env.ref(menu_xmlid)
        scene_key = f"entry.{menu_xmlid}"
        self.assertIn(
            (menu.id, menu.action.id),
            published_native_scene_rows(published_route_authority(manager_env), scene_key),
        )
        self.assertFalse(published_native_scene_rows(published_route_authority(config_env), scene_key))
        result = UiContractV2Handler(manager_env, su_env=self.env["ir.model"].sudo().env).handle({
            "params": {
                "source_type": "scene_contract", "scene_key": scene_key, "record_id": policy.id,
                "render_profile": "edit", "client_type": "web_pc",
                "accepted_contract_versions": ["2.7.x"],
                "client_contract_capabilities": list(WEB_CLIENT_CONTRACT_CAPABILITIES),
            },
        })
        if hasattr(result, "to_legacy_dict"):
            result = result.to_legacy_dict()
        self.assertTrue(result.get("ok", True), result.get("error"))
        record = result["data"]["dataContract"]["mainData"]
        self.assertEqual((record["id"], record["fact_type"], record["policy_version"]),
                         (policy.id, "policy_document", "V1"))

        project = self.env["project.project"].with_context(tracking_disable=True).create({
            "name": "Known historical document project", "company_id": manager_env.company.id,
        })
        linked = self.env[documents._name].create({
            "fact_type": "company_document_archive", "project_id": project.id,
        })
        unknown = self.env[documents._name].create({
            "fact_type": "company_document_archive", "company_id": manager_env.company.id,
        })
        legacy = linked | unknown
        legacy.flush_recordset(["company_id", "project_id"])
        self.env.cr.execute(
            "UPDATE sc_document_admin_document SET company_id = NULL WHERE id IN %s", (tuple(legacy.ids),),
        )
        migration = Path(__file__).resolve().parents[1] / "migrations/17.0.0.195/post-migrate.py"
        runpy.run_path(str(migration))["migrate"](self.env.cr, "17.0.0.194")
        legacy.invalidate_recordset(["company_id"])
        self.assertEqual(linked.company_id.id, manager_env.company.id)
        self.assertFalse(unknown.company_id)


    def _assert_installed_social_fund_scope(self, manager_env, config_env, foreign_company):
        from odoo.addons.smart_core.delivery.runtime_route_authority import (
            published_native_scene_rows,
            published_route_authority,
        )
        from odoo.addons.smart_core.handlers.api_data import ApiDataHandler
        from odoo.addons.smart_core.handlers.execute_button import ExecuteButtonHandler

        payroll = manager_env["sc.hr.payroll.document"]
        contributions = payroll.create([
            {"fact_type": "social_person_registration", "employee_name": "Synthetic enrollment"},
            {"fact_type": "social_registration"},
            {"fact_type": "provident_fund_registration", "employee_name": "Synthetic contributor",
             "period_year": 2026, "period_month": 10, "payer_unit": "Synthetic payer",
             "provident_fund_account": "FUND-TEST", "provident_fund_base": 5000},
        ])
        provident = contributions.filtered(lambda record: record.fact_type == "provident_fund_registration")
        salary = self.env[payroll._name].create({
            "fact_type": "salary_registration", "company_id": manager_env.company.id,
        })
        foreign = self.env[payroll._name].create({
            "fact_type": "provident_fund_registration", "company_id": foreign_company.id,
        })
        listing = ApiDataHandler(manager_env).run(payload={"params": {
            "op": "list", "model": payroll._name, "fields": ["id", "fact_type"],
            "domain": [("id", "in", [*contributions.ids, salary.id, foreign.id])],
        }})
        self.assertIsInstance(listing, tuple, listing)
        self.assertEqual({row["id"] for row in listing[0]["records"]}, set(contributions.ids))
        with self.assertRaises(AccessError), self.env.cr.savepoint():
            payroll.create({"fact_type": "salary_registration"})
        with self.assertRaises(AccessError), self.env.cr.savepoint():
            provident.write({"fact_type": "salary_registration"})
        self.assertEqual(provident.fact_type, "provident_fund_registration")

        menu_xmlid = "smart_construction_core.menu_sc_product_social_fund_v1"
        menu = self.env.ref(menu_xmlid)
        action_id = menu.action.id
        scene_key = f"entry.{menu_xmlid}"
        self.assertIn((menu.id, action_id), published_native_scene_rows(published_route_authority(manager_env), scene_key))
        self.assertFalse(published_native_scene_rows(published_route_authority(config_env), scene_key))

        def read():
            result = UiContractV2Handler(manager_env, su_env=self.env["ir.model"].sudo().env).handle({
                "params": {
                    "source_type": "scene_contract", "scene_key": scene_key, "record_id": provident.id,
                    "render_profile": "edit", "client_type": "web_pc",
                    "accepted_contract_versions": ["2.7.x"],
                    "client_contract_capabilities": list(WEB_CLIENT_CONTRACT_CAPABILITIES),
                },
            })
            if hasattr(result, "to_legacy_dict"):
                result = result.to_legacy_dict()
            self.assertTrue(result.get("ok", True), result.get("error"))
            self.assertEqual(result["data"]["dataContract"]["mainData"]["id"], provident.id)
            return result["data"]

        for name, previous, expected in (
            ("action_submit", "draft", "in_progress"),
            ("action_done", "in_progress", "done"),
        ):
            contract = read()
            self.assertEqual(contract["dataContract"]["mainData"]["state"], previous)
            [rule] = [
                rule for rule in contract["actionContract"]["actionRuleList"]
                if (rule.get("button") or {}).get("name") == name
            ]
            result = ExecuteButtonHandler(manager_env).run(payload={
                "meta": {"scene_key": scene_key, "action_id": action_id, "menu_id": menu.id},
                "params": {"model": payroll._name, "res_id": provident.id, "button": {
                    "name": name, "type": "object", "execution_scope": "record",
                    "action_id": rule["actionId"], "source_channel": rule["sourceChannel"],
                    "source_widget_id": rule["sourceWidgetId"], "backend_identity": rule["backendIdentity"],
                }},
            })
            self.assertTrue(result.get("ok"), result)
            self.assertEqual(provident.state, expected)
        self.assertEqual(read()["dataContract"]["mainData"]["state"], "done")

    def _assert_installed_quality_and_labor_actions(self):
        for scope, actions in (
            ("quality", ("action_sc_check_standard", "action_sc_check_standard_item")),
            ("labor", ("action_sc_product_labor_realname_v1", "action_sc_product_labor_cost_v1",
                       "action_sc_product_labor_deduction_v1")),
        ):
            groups = self.env["res.groups"]
            for level in ("read", "user", "manager"):
                groups |= self.env.ref(f"smart_construction_core.group_sc_cap_{scope}_{level}")
            for xmlid in actions:
                with self.subTest(action=xmlid):
                    action = self.env.ref(f"smart_construction_core.{xmlid}")
                    self.assertEqual(set(action.groups_id.ids), set(groups.ids))
                    model = self.env["ir.model"]._get(action.res_model)
                    access = self.env["ir.model.access"].search([
                        ("model_id", "=", model.id), ("perm_read", "=", True), ("group_id", "in", groups.ids),
                    ])
                    self.assertEqual(set(access.group_id.ids), set(groups.ids))

    def _assert_installed_project_intake_scene(self):
        import logging
        from collections import Counter
        from dataclasses import replace
        from time import perf_counter_ns
        from odoo.addons.smart_core.app_config_engine.services.assemblers.page_assembler import PageAssembler
        from odoo.addons.smart_core.core.native_view_projection import project_native_view
        from odoo.addons.smart_core.core.system_init_request_context import SystemInitRequestContext
        from odoo.addons.smart_core.delivery.effective_delivery_service import EffectiveDeliveryService
        from odoo.addons.smart_core.handlers.ui_contract_v2 import CONTRACT_PROJECTION_HOT_CACHE
        from odoo.addons.smart_core.handlers.ui_contract_v2_authority import (
            native_relation_scene_key,
            seal_runtime_contract,
        )
        from ..services import role_catalog_contract

        self._ensure_published_scenario_fixture()
        menu = self.env.ref("smart_construction_core.menu_sc_project_initiation")
        action = menu.action
        actor = self.env["res.users"].with_context(no_reset_password=True).create({
            "name": "Project intake contract fact", "login": "project-intake-contract-fact",
            "company_id": self.env.company.id, "company_ids": [(6, 0, self.env.company.ids)],
            "groups_id": [(6, 0, [self.env.ref("base.group_user").id,
                                  self.env.ref("smart_construction_core.group_sc_role_project_manager").id])],
        })
        env = menu.with_user(actor).with_context(allowed_company_ids=actor.company_ids.ids).env
        scene_key = native_relation_scene_key(env, action.id, menu.id)
        payload = {
            "params": {
                "source_type": "scene_contract",
                "scene_key": scene_key,
                "client_type": "web_pc",
                "accepted_contract_versions": ["2.7.x"],
                "client_contract_capabilities": list(WEB_CLIENT_CONTRACT_CAPABILITIES),
            },
        }
        published = EffectiveDeliveryService(env).resolve(request_context=SystemInitRequestContext(env))
        policy = env["sc.product.policy"]
        foreign_product = replace(published, identity={**published.identity, "product_key": "other.product"})
        with patch.object(type(policy), "_published_route_snapshot") as remember:
            policy._remember_startup_route_authority(foreign_product)
            remember.assert_not_called()
        dialog_builds = Counter()
        full_actor_field_reads = Counter()
        full_actor_field_ms = 0.0
        build_dialog = PageAssembler._build_relation_search_dialog_contract
        project_model = type(env[action.res_model])
        project_fields_get = project_model.fields_get

        def count_dialog(assembler, relation, *, model_name):
            dialog_builds[(id(assembler.env), relation, model_name)] += 1
            return build_dialog(assembler, relation, model_name=model_name)

        def count_project_fields(recordset, allfields=None, attributes=None):
            nonlocal full_actor_field_ms
            started = perf_counter_ns()
            result = project_fields_get(recordset, allfields=allfields, attributes=attributes)
            if not recordset.env.su and not attributes and (
                not allfields or set(allfields) == set(recordset._fields)
            ):
                full_actor_field_reads[id(recordset.env)] += 1
                full_actor_field_ms += (perf_counter_ns() - started) / 1_000_000
            return result

        with patch("odoo.addons.smart_core.delivery.runtime_route_authority._build_runtime_route_authority",
                   side_effect=AssertionError("Scene open must reuse the startup publication verdict")) as rebuild, patch(
            "odoo.addons.smart_core.handlers.ui_contract_v2.project_native_view", wraps=project_native_view,
        ) as native_projection, patch.object(
            role_catalog_contract, "load_database_role_contract", wraps=role_catalog_contract.load_database_role_contract,
        ) as load_role_contract, patch.object(PageAssembler, "_build_relation_search_dialog_contract", count_dialog), patch.object(
            project_model, "fields_get", count_project_fields,
        ):
            policy._remember_startup_route_authority(published)
            load_role_contract.reset_mock()
            full_actor_field_reads.clear()
            full_actor_field_ms = 0.0
            result = UiContractV2Handler(env, su_env=env["ir.model"].sudo().env).handle(payload)
            rebuild.assert_not_called()

        self.assertTrue(result.ok, result.error)
        self.assertEqual(result.data["sceneEnvelope"]["nativeTarget"]["actionId"], action.id)
        self.assertEqual(result.data["sceneEnvelope"]["nativeTarget"]["menuId"], menu.id)
        self.assertEqual(result.data["pageInfo"]["viewType"], "form")
        self.assertLessEqual(load_role_contract.call_count, 2)
        self.assertTrue(dialog_builds)
        self.assertEqual(sum(dialog_builds.values()), len(dialog_builds), dialog_builds)
        self.assertLessEqual(sum(full_actor_field_reads.values()), 4, full_actor_field_reads)
        timings = result.meta["scene_entry_timing_ms"]
        self.assertIn("declaration_registry", timings)
        self.assertIn("native_target_binding", timings)
        logging.getLogger(__name__).info(
            "project_intake_candidate profile=%s", json.dumps({
                "entry_ms": timings,
                "projection_stages_ms": result.meta["projection_cache"]["stages_ms"],
                "projection_ms": result.meta["elapsed_ms"],
                "native_view_projection_calls": native_projection.call_count,
                "role_policy_loads": load_role_contract.call_count,
                "relation_dialog_builds": sum(dialog_builds.values()),
                "relation_dialog_build_scopes": len(dialog_builds),
                "full_actor_field_reads_per_environment": sorted(full_actor_field_reads.values()),
                "full_actor_field_ms": round(full_actor_field_ms, 3),
            }, sort_keys=True),
        )
        etag = result.data["meta"]["etag"]
        self.assertTrue(etag)
        conditional = UiContractV2Handler(env, su_env=env["ir.model"].sudo().env)
        with patch.object(conditional, "_client_contract_etag", return_value=etag), patch.object(
            CONTRACT_PROJECTION_HOT_CACHE, "get_assembled_runtime_etag", return_value=etag,
        ) as early_etag, patch(
            "odoo.addons.smart_core.handlers.ui_contract_v2_authority.seal_runtime_contract",
            wraps=seal_runtime_contract,
        ) as seal:
            revalidated = conditional.handle(payload)

        self.assertTrue(revalidated.ok, revalidated.error)
        early_etag.assert_not_called()
        seal.assert_called_once()

    def _assert_practice_configuration_contracts(self):
        from odoo.addons.smart_core.delivery.delivery_engine import DeliveryEngine
        from odoo.addons.smart_core.delivery.menu_service import MenuService
        from odoo.addons.smart_core.delivery.native_config_menu_projection import _action_payload
        from odoo.addons.smart_core.delivery.scene_shell_compiler import SceneShellCompiler
        from odoo.addons.smart_core.handlers.api_data import ApiDataHandler
        from odoo.addons.smart_core.handlers.api_onchange import ApiOnchangeHandler
        from odoo.addons.smart_core.handlers.execute_button import ExecuteButtonHandler

        from ..handlers.product_system_parameter_catalog import ProductSystemParameterCatalogHandler
        from ..handlers.product_system_parameter_change import (
            ProductSystemParameterPublishHandler,
            ProductSystemParameterRollbackHandler,
        )
        from odoo.addons.smart_core.handlers.ui_contract_v2_authority import native_relation_scene_key

        def contract(action, view_type, **params):
            result = UiContractV2Handler(self.env, su_env=self.env["ir.model"].sudo().env).handle({
                "params": {
                    "source_type": "scene_contract",
                    "scene_key": native_relation_scene_key(self.env, action.id, 0),
                    "view_type": view_type,
                    "client_type": "web_pc",
                    "accepted_contract_versions": ["2.7.x"],
                    "client_contract_capabilities": list(WEB_CLIENT_CONTRACT_CAPABILITIES),
                    "delivery_profile": "full",
                    **params,
                },
            })
            self.assertTrue(result.ok, result.error)
            return result.data

        approval_action = self.env.ref("smart_construction_core.action_sc_approval_policy")
        approval = contract(approval_action, "form", record_id="new", render_profile="edit")
        view_id = approval["dataContract"]["dataMeta"]["sourceContext"]["formViewId"]
        native_events = self.env[approval_action.res_model]._onchange_methods
        expected_fields = {"approval_required", "mode"}
        self.assertTrue(all(native_events.get(field) for field in expected_fields))
        onchange_fields = {
            row["sourceWidgetId"] for row in approval["actionContract"]["actionRuleList"]
            if row.get("intent") == "api.onchange"
        }
        self.assertTrue({f"field.{field}" for field in expected_fields} <= onchange_fields, onchange_fields)
        changed = ApiOnchangeHandler(self.env).run(payload={"params": {
            "model": approval_action.res_model, "view_id": view_id, "include_v2_patch": True,
            "changed_fields": ["approval_required"], "values": {"approval_required": False},
            "context": {"active_action_id": approval_action.id},
        }})
        self.assertTrue(changed.get("ok"), changed)
        self.assertEqual(changed["data"]["applied_fields"], ["approval_required"])
        self.assertEqual(changed["data"]["patch"]["mode"], "none")

        scenario_action = self.env.ref(
            "smart_construction_scene.action_sc_enterprise_scenario_activation", raise_if_not_found=False,
        )
        if scenario_action:
            scenario = contract(scenario_action, "tree")
            [center_group] = [
                row for row in scenario["searchContract"]["group_by"]
                if row.get("field") == "sc_enablement_center"
            ]
            self.assertTrue(center_group["default"], center_group)
            self.assertEqual(center_group["label"], "业务中心")
            rules = {
                row["button"]["name"]: row for row in scenario["actionContract"]["actionRuleList"]
                if row.get("sourceChannel") == "native_tree_row_action"
            }
            self.assertEqual(set(rules), {
                node.get("name") for node in scenario_action.view_id._get_combined_arch().iter("button")
            })
            statuses = {row.get("backendIdentity"): row for row in scenario["statusContract"]["buttonStatus"]}
            for rule in rules.values():
                self.assertEqual(rule["executionScope"], "record")
                self.assertTrue(rule["allowed"], rule)
                self.assertTrue(rule["entitlementEvaluated"], rule)
                self.assertTrue(statuses[rule["backendIdentity"]]["visible"], rule)
                self.assertFalse(statuses[rule["backendIdentity"]]["disabled"], rule)

            self._ensure_published_scenario_fixture()
            candidates = self.env[scenario_action.res_model].search([("active", "=", True)])
            row = candidates.filtered("sc_product_released")[:1]
            self.assertTrue(row, "the installed release has no scenario available to enable")
            from odoo.addons.smart_construction_scene.services.business_scene_enablement import business_key
            from odoo.addons.smart_construction_scene.services.tenant_scene_activation import write_tenant_enablement

            write_tenant_enablement(self.env, self.env.company.id, business_key(row.code), False)
            row.invalidate_recordset(["sc_company_enabled"])
            self.assertFalse(row.sc_company_enabled)

            for method, enabled in (("action_enable_for_company", True), ("action_disable_for_company", False)):
                rule = rules[method]
                result = ExecuteButtonHandler(self.env).run(payload={
                    "meta": {"action_id": scenario_action.id,
                             "scene_key": native_relation_scene_key(self.env, scenario_action.id, 0)},
                    "params": {"model": row._name, "res_id": row.id, "button": {
                        "name": method, "type": "object", "execution_scope": "record",
                        "action_id": rule["actionId"], "source_channel": rule["sourceChannel"],
                        "source_widget_id": rule["sourceWidgetId"], "backend_identity": rule["backendIdentity"],
                    }},
                })
                self.assertTrue(result.get("ok"), result)
                self.assertEqual(row.sc_company_enabled, enabled)


        parameter_menu = self.env.ref("smart_construction_core.menu_sc_product_system_parameter_v1")
        target = _action_payload(self.env, parameter_menu)
        self.assertEqual((target["type"], target["surface"], target["route"], target["delivery_scope"]), (
            "admin_surface", "system_parameters", "/admin/system-parameters", "configuration",
        ))
        parameter_action = parameter_menu.action
        scene_key = "entry.smart_construction_core.menu_sc_product_system_parameter_v1"
        scene_target = {"type": "scene", "scene_key": scene_key}
        pair = {"menu_id": parameter_menu.id, "action_id": parameter_action.id}
        nav = [{
            **pair,
            "key": "system_parameters",
            "label": parameter_menu.name,
            "entry_target": scene_target,
            "scene_key": scene_key,
            "children": [],
            "meta": {**pair, "entry_target": scene_target,
                     "menu_xmlid": "smart_construction_core.menu_sc_product_system_parameter_v1"},
        }]
        engine = DeliveryEngine(self.env)
        normalized = engine._normalize_delivery_nav_refs(nav)
        compiled = SceneShellCompiler().compile(normalized, designed_scene_keys=[]).nav
        published = dict(normalized[0]["entry_target"])
        final_nav, final_authority = MenuService.project_final_navigation_routes(compiled, {
            "primary_actions": [{**pair, "entry_target": published, "route": published.get("route", "")}],
        })
        self.assertEqual(final_nav[0]["entry_target"]["type"], "admin_surface")
        self.assertEqual(final_nav[0]["route"], "/admin/system-parameters")
        self.assertEqual(final_authority["primary_actions"][0]["route"], "/admin/system-parameters")

        approval_policy = self.env["sc.approval.policy"]
        with self.assertRaisesRegex(ValidationError, "业务单据"):
            approval_policy.create({"name": "Incomplete approval policy"})
        company = self.env["sc.tenant.company.registration"]._create_non_customer_space(
            tenant_key="approval-rule-entry-closure", purpose="test", company_name="Approval entry test",
        ).company_id
        admin_group = self.env.ref("smart_construction_core.group_sc_cap_business_config_admin")
        data_group = self.env.ref("smart_core.group_smart_core_non_customer_data_user")
        admin = self.env["res.users"].with_context(no_reset_password=True).create({
            "name": "Approval entry tester", "login": "approval_entry_closure",
            "groups_id": [(6, 0, (admin_group | data_group).ids)],
            "company_id": company.id, "company_ids": [(6, 0, company.ids)],
        })
        actor = approval_policy.with_user(admin).with_context(allowed_company_ids=company.ids)
        self.assertFalse(actor.env.su)
        with self.assertRaisesRegex(UserError, "有效步骤"), self.env.cr.savepoint():
            actor.create({"name": "Payment approval without a review step", "target_model": "payment.request"})
        created = ApiDataHandler(actor.env).run(payload={"params": {
            "op": "create", "model": actor._name,
            "vals": {"name": "Payment approval policy", "target_model": "payment.request",
                     "approval_required": True, "mode": "single",
                     "step_ids": [[0, 0, {"name": "财务中心审核", "approval_scope_key": "finance_manager"}]]},
        }})
        self.assertIsInstance(created, tuple, created)
        created_data, create_meta = created
        self.assertEqual(create_meta["op"], "create")
        payment = actor.get_active_policy("payment.request", company=company)
        self.assertEqual(payment.id, created_data["id"])
        self.assertTrue(payment.code)
        self.assertEqual(payment.company_id, company)
        self.assertEqual(payment.mode, "single")
        self.assertEqual(payment.step_ids.approval_scope_key, "finance_manager")
        self.assertTrue(payment.step_ids.tier_definition_id.sudo().active)
        with self.assertRaisesRegex(UserError, "更改所属公司"):
            payment.write({"company_id": self.env.company.id})
        definition = payment.step_ids.tier_definition_id.sudo()
        definition_fields = ["model", "server_action_id", "rejected_server_action_id"]
        original_execution = definition.read(definition_fields)
        with self.assertRaisesRegex(UserError, "更改适用的业务单据"):
            payment.write({"target_model": "sc.expense.claim"})
        self.assertEqual(definition.read(definition_fields), original_execution)
        with self.assertRaisesRegex(UserError, "有权限的公司"):
            actor.create({
                "name": "Out-of-scope payment approval",
                "target_model": "payment.request",
                "company_id": self.env.company.id,
            })
        self.assertEqual(payment.company_id, company)
        self.assertEqual(payment.step_ids.tier_definition_id.sudo().company_id, company)
        shared = approval_policy.create({
            "name": "Shared payment approval template",
            "target_model": "payment.request",
            "company_id": False,
            "active": False,
            "step_ids": [(0, 0, {"name": "Shared review", "approval_scope_key": "finance_manager"})],
        })
        step_model = actor.env["sc.approval.step"]
        shared_step = step_model.browse(shared.step_ids.id)
        with self.assertRaisesRegex(UserError, "有权限的公司"):
            step_model.create({
                "name": "Extra step on shared payment policy", "policy_id": shared.id,
                "approval_scope_key": "finance_manager",
            })
        with self.assertRaisesRegex(UserError, "有权限的公司"):
            shared_step.write({"name": "Replacement shared review"})
        with self.assertRaisesRegex(UserError, "有权限的公司"):
            shared_step.unlink()
        with self.assertRaisesRegex(UserError, "有权限的公司"):
            actor.browse(shared.id).sync_tier_definitions()
        foreign_rule = approval_policy.search([
            ("company_id", "=", self.env.company.id), ("target_model", "!=", "payment.request"),
        ], limit=1)
        self.assertTrue(foreign_rule)
        for other_rule in (shared, foreign_rule):
            with self.assertRaisesRegex(UserError, "更改所属规则"):
                payment.step_ids.write({"policy_id": other_rule.id})
        with self.assertRaisesRegex(UserError, "同步生成"):
            payment.step_ids.write({"tier_definition_id": False})
        self.assertEqual(shared.step_ids.name, "Shared review")
        with self.assertRaisesRegex(UserError, "有效步骤"), self.env.cr.savepoint():
            payment.step_ids.with_context(skip_tier_sync=True).write({"active": False})
        with self.assertRaisesRegex(UserError, "有效步骤"), self.env.cr.savepoint():
            payment.step_ids.with_context(skip_delete_guard=True).unlink()
        self.assertTrue(definition.active)
        payment.write({"step_ids": [
            (1, payment.step_ids.id, {"active": False}),
            (0, 0, {"name": "替换审核步骤", "approval_scope_key": "finance_manager"}),
        ]})
        replacement_definition = payment.step_ids.filtered("active").tier_definition_id.sudo()
        self.assertTrue(replacement_definition.active)
        self.assertFalse(definition.active)
        payment.write({"mode": "linear"})
        self.assertTrue(replacement_definition.approve_sequence)
        payment.write({"approval_required": False})
        self.assertEqual(payment.mode, "none")
        self.assertFalse(replacement_definition.active)

        catalog = ProductSystemParameterCatalogHandler(actor.env).handle()
        self.assertTrue(catalog["ok"], catalog)
        keys = {row["key"] for row in catalog["data"]["parameters"]}
        self.assertIn("cost_ledger_source", keys)
        self.assertNotIn("approval_mode", keys)
        rejected = ProductSystemParameterPublishHandler(actor.env).run({
            "parameter_key": "approval_mode", "proposed_value": "single",
        })
        self.assertFalse(rejected["ok"], rejected)
        self.assertEqual(rejected["data"]["reason_code"], "UNKNOWN_PARAMETER")
        stale_change = actor.env["sc.product.system.parameter.change"].sudo().create({
            "parameter_key": "approval_mode", "state": "published",
            "proposed_value": "single", "previous_value": "multi",
        })
        rollback = ProductSystemParameterRollbackHandler(actor.env).run({"change_id": stale_change.id})
        self.assertFalse(rollback["ok"], rollback)
        self.assertEqual(rollback["data"]["reason_code"], "CHANGE_NOT_ROLLBACKABLE")
        self.assertEqual(payment.mode, "none")

    def _assert_installed_wbs_command_facts(self):
        from odoo.addons.smart_core.delivery.scene_identity import native_delegate_scene_key
        from odoo.tools.safe_eval import safe_eval

        action = self.env.ref('smart_construction_core.action_work_breakdown')
        menu = self.env.ref('smart_construction_core.menu_sc_project_work_breakdown')
        view = self.env.ref('smart_construction_core.view_work_breakdown_tree')
        self.assertEqual(menu.action, action)
        self.assertEqual(action.view_id, view)
        expected_methods = {
            'action_wbs_add_sibling', 'action_wbs_add_child', 'action_wbs_indent',
            'action_wbs_outdent', 'action_wbs_move_up', 'action_wbs_move_down',
        }
        installed_commands = safe_eval(action.context)['hierarchy_commands']
        self.assertEqual(len(installed_commands), len(expected_methods))
        self.assertEqual({command['method'] for command in installed_commands}, expected_methods)
        native_buttons = view.sudo()._get_combined_arch().xpath('./header/button')
        self.assertEqual(len(native_buttons), len(expected_methods))
        native_by_method = {button.get('name'): button for button in native_buttons}
        self.assertEqual(set(native_by_method), expected_methods)

        scene_key = native_delegate_scene_key(
            menu_id=menu.id, action_id=action.id,
            menu_xmlid=menu.get_external_id()[menu.id], action_xmlid=action.get_external_id()[action.id],
        )
        response = UiContractV2Handler(self.env, su_env=self.env['ir.model'].sudo().env).handle({
            'op': 'action_open',
            'model': action.res_model,
            'action_id': action.id,
            'menu_id': menu.id,
            'scene_key': scene_key,
            'view_type': 'tree',
            'render_profile': 'readonly',
            'client_type': 'web_pc',
            'accepted_contract_versions': ['2.7.x'],
            'client_contract_capabilities': list(WEB_CLIENT_CONTRACT_CAPABILITIES),
            'delivery_profile': 'full',
            'context': {'company_id': self.env.company.id},
        })
        envelope = response.to_legacy_dict() if hasattr(response, 'to_legacy_dict') else response
        self.assertTrue(envelope.get('ok', True), envelope.get('error'))
        contract = envelope['data']
        self.assertEqual(contract['pageInfo']['model'], action.res_model)
        scene = contract['sceneEnvelope']
        self.assertEqual(scene['identity']['key'], scene_key)
        self.assertEqual(scene['nativeTarget']['actionId'], action.id)
        self.assertEqual(scene['nativeTarget']['menuId'], menu.id)
        profile = contract['layoutContract']['listProfile']['collection_presentation']
        self.assertEqual(profile['semantic'], 'hierarchy_planner')
        config = profile['config']
        keys = ('key', 'label', 'kind', 'method', 'placement', 'availability_field')
        self.assertEqual(
            [tuple(command[key] for key in keys) for command in config['commands']],
            [tuple(command[key] for key in keys) for command in installed_commands],
        )
        rules = contract['actionContract']['actionRuleList']
        statuses = contract['statusContract']['buttonStatus']
        for command in installed_commands:
            method = command['method']
            with self.subTest(wbs_command=method):
                native = native_by_method[method]
                self.assertEqual(native.get('type'), command['kind'])
                self.assertEqual(native.get('string'), command['label'])
                self.assertIn(command['availability_field'], config['list']['fields'])
                matches = [rule for rule in rules if (rule.get('button') or {}).get('name') == method]
                self.assertEqual(len(matches), 1, matches)
                rule = matches[0]
                self.assertEqual(rule['sourceChannel'], 'native_tree_toolbar_action', rule)
                self.assertEqual(rule['sourceWidgetId'], 'page.header', rule)
                self.assertEqual(rule['button']['type'], native.get('type'), rule)
                self.assertEqual(rule['selection'], safe_eval(native.get('context'))['selection'], rule)
                self.assertEqual(rule['executionScope'], 'record', rule)
                self.assertEqual(rule['refreshMode'], 'partial', rule)
                self.assertTrue(rule['actionId'] and rule['backendIdentity'], rule)
                self.assertEqual(
                    (rule.get('allowed'), rule.get('enabled'), rule.get('disabled'), rule.get('entitlementEvaluated')),
                    (True, True, False, True),
                    rule,
                )
                matches = [
                    status for status in statuses
                    if status.get('backendIdentity') == rule['backendIdentity']
                    or status.get('btnId') in {f"btn.{rule['actionId']}", f"btn.{rule['actionKey']}"}
                ]
                self.assertEqual(len(matches), 1, matches)
                status = matches[0]
                self.assertEqual((status['visible'], status['disabled']), (True, False), status)
        return len(installed_commands)

    def _assert_installed_collection_favorite_contract(self):
        menu = self.env.ref('smart_construction_core.menu_sc_project_project')
        action = menu.action
        view_id = next(view_id for view_id, mode in action.views if mode == 'tree')
        native_view = self.env['ir.ui.view'].browse(view_id)
        favorite = native_view._get_combined_arch().xpath(
            './field[@widget="boolean_favorite"]'
        )
        self.assertEqual(len(favorite), 1)
        field = favorite[0].get('name')
        native_field = self.env[action.res_model].fields_get([field])[field]
        self.assertFalse(native_field['readonly'])
        result = UiContractV2Handler(
            self.env, su_env=self.env['ir.model'].sudo().env,
        ).handle({
            'op': 'action_open',
            'model': action.res_model,
            'action_id': action.id,
            'menu_id': menu.id,
            'scene_key': 'entry.smart_construction_core.menu_sc_project_project',
            'view_type': 'tree',
            'client_type': 'web_pc',
            'accepted_contract_versions': ['2.7.x'],
            'client_contract_capabilities': list(WEB_CLIENT_CONTRACT_CAPABILITIES),
            'delivery_profile': 'full',
            'context': {'company_id': self.env.company.id},
        })
        if hasattr(result, 'to_legacy_dict'):
            result = result.to_legacy_dict()
        self.assertTrue(result.get('ok', True), result.get('error'))
        contract = result['data']
        from odoo.addons.smart_core.core.unified_page_contract_v2_client import trim_unified_page_contract_v2
        native_open = str(native_view._get_combined_arch().get('open_form_view', '1')).lower() not in ('0', 'false')
        self.assertTrue(native_open)
        record_actions = [
            row for row in contract['actionContract']['actionRuleList']
            if row.get('sourceWidgetId') == 'page.row' and row.get('target', {}).get('record_entry')
        ]
        self.assertEqual(len(record_actions), 1)
        record_action, = record_actions
        self.assertEqual(record_action['target']['record_entry'], {
            'model': action.res_model, 'record_id': '${id}', 'entry_intent': 'open',
            'model_write_authority': self.env[action.res_model].check_access_rights('write', raise_exception=False),
            'action_id': action.id, 'menu_id': menu.id,
        })
        compact = trim_unified_page_contract_v2(contract, client_type='harmony_h5', max_actions=1)
        self.assertEqual(compact['actionContract']['actionRuleList'], [record_action])
        self.assertIn(record_action['actionId'], compact['actionContract']['dependencyGraph']['page.row'])
        policies = contract['actionContract']['surfacePolicies']
        import_policy = policies['import_idempotency']
        self.assertEqual(import_policy['phase'], 'execute')
        self.assertEqual(import_policy['key_param'], 'idempotency_key')
        self.assertEqual(import_policy['key_prefix'], 'import:v2:')
        self.assertEqual(import_policy['claim'], 'database_unique_commit_with_import')
        self.assertEqual(
            self.env['sc.idempotency.record']._fields['private_result_json'].groups,
            'base.group_system',
        )
        action_results = policies['batch_failure_results']
        self.assertEqual(action_results['execution_intent'], 'api.data.batch')
        self.assertEqual(action_results['query']['intent'], 'batch.result.query')
        self.assertEqual(action_results['query']['ordering'], 'snapshot_request_order')
        from odoo.addons.smart_core.core.extension_loader import handlers_for_env
        handler = handlers_for_env(self.env)[action_results['query']['intent']]
        self.assertEqual(handler.EXECUTION_POLICIES, ('read',))
        self.assertEqual(action_results['retention_seconds'], 86400)
        self.assertIn('sc.api.data.batch.result', self.env)
        actions = policies['collection_field_actions']
        self.assertEqual(set(actions), {field})
        declared = actions[field]
        self.assertEqual(declared['value_type'], native_field['type'])
        self.assertEqual(declared['read']['fields'], ['id', field, '_sc_record_version'])
        self.assertEqual(declared['return_fields'], [field])
        self.assertEqual(declared['version_policy']['request_param'], 'if_match')
        self.assertEqual(declared['version_policy']['receipt']['version_field'], 'record_version')
        self.assertEqual(declared['version_policy']['receipt']['field_results'], {
            'response_field': 'field_results',
            'mapping': 'return_fields_order',
            'included_when_record_status': 'available',
            'status_field': 'status',
            'available_status': 'available',
            'omitted_status': 'omitted',
            'reason_field': 'reason',
            'reasons': {
                'unavailable': 'field_identity_or_read_access_unavailable',
                'not_projected': 'readable_field_missing_from_projection',
            },
        })

    def _assert_account_chart_acceptance_identity(self):
        menu_key = 'smart_construction_core.menu_sc_account_chart_foundation'
        action_key = 'smart_construction_core.action_sc_account_chart_foundation'
        menu = self.env.ref(menu_key)
        action = self.env.ref(action_key)
        self.assertEqual(menu.action, action)
        self.assertEqual(action.res_model, 'account.account')

        center = self.env.ref('smart_construction_core.menu_sc_accounting_center')
        root = self.env.ref('smart_construction_core.menu_sc_root')
        capability = self.env.ref('smart_construction_core.group_sc_cap_accounting_read')
        self.assertEqual(menu.parent_id, center)
        self.assertEqual(center.parent_id, root)
        self.assertEqual(menu.groups_id, capability)
        self.assertEqual(center.groups_id, capability)
        self.assertEqual(action.groups_id, capability)

        scene_key = 'entry.' + menu_key
        result = UiContractV2Handler(self.env).handle({
            'op': 'action_open', 'model': action.res_model, 'action_id': action.id,
            'menu_id': menu.id, 'scene_key': scene_key,
            'view_type': 'tree', 'client_type': 'web_pc', 'delivery_profile': 'full',
            'accepted_contract_versions': ['2.7.x'],
            'client_contract_capabilities': list(WEB_CLIENT_CONTRACT_CAPABILITIES),
        })
        self.assertTrue(result.ok, result.error)
        scene = result.data['sceneEnvelope']
        target = scene['nativeTarget']
        self.assertEqual(scene['identity']['key'], scene_key)
        self.assertEqual((target['model'], target['menuId'], target['actionId']), (action.res_model, menu.id, action.id))

        supplier_view = self.env.ref('smart_construction_core.view_sc_supplier_partner_form')
        field = next(node for node in supplier_view._get_combined_arch().iter('field')
                     if node.get('name') == 'property_account_payable_id')
        declared = ast.literal_eval(field.get('options'))['relation_entry']
        supplier_menu = self.env.ref('smart_construction_core.menu_sc_supplier_partner')
        role = self.env.ref('smart_construction_core.group_sc_role_partner_manager')
        company = self.env.company
        user = self.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'Supplier partner manager', 'login': 'supplier-partner-manager',
            'company_id': company.id, 'company_ids': [(6, 0, company.ids)],
            'groups_id': [(6, 0, [
                self.env.ref('base.group_user').id,
                role.id,
                self.env.ref(
                    'smart_construction_core.group_sc_cap_accounting_manager'
                ).id,
            ])],
        })
        scene_publisher = self.env.ref(
            'smart_construction_scene.action_sc_enterprise_scenario_activation',
            raise_if_not_found=False,
        )
        env = supplier_view.with_user(user).env
        form = UiContractV2Handler(env, su_env=env['ir.model'].sudo().env).handle({
            'op': 'model', 'model': supplier_view.model,
            'action_id': supplier_menu.action.id, 'menu_id': supplier_menu.id,
            'scene_key': 'entry.smart_construction_core.menu_sc_supplier_partner',
            'view_type': 'form', 'render_profile': 'create',
            'client_type': 'web_pc', 'delivery_profile': 'full',
            'accepted_contract_versions': ['2.7.x'],
            'client_contract_capabilities': list(WEB_CLIENT_CONTRACT_CAPABILITIES),
        })
        self.assertTrue(form.ok, form.error)
        nodes = list(form.data['layoutContract']['containerTree'])
        while nodes:
            node = nodes.pop()
            if node.get('name') == field.get('name') and node.get('type') == 'field':
                break
            nodes.extend(node.get('children') or [])
        else:
            self.fail('Installed supplier form did not project its payable-account field')
        info = node['fieldInfo']
        entry = info.get('relation_entry') or info['relationEntry']
        self.assertIs(ast.literal_eval(field.get('required')), False)
        self.assertIs(info['required'], False, info)
        self.assertTrue(form.data['statusContract']['globalStatus']['effectiveRecordCapabilities']['create'])
        if not scene_publisher:
            # A leaf installation has native views and ACLs, but no business Scene publisher.
            self.assertIs(entry['can_create'], False, entry)
            self.assertEqual(entry['create_mode'], 'disabled', entry)
            self.assertEqual(entry['reason_code'], 'RELATION_CREATE_SCENE_NOT_PUBLISHED')
            return 'unpublished_scene_create_disabled'
        self.assertEqual(entry['create_mode'], declared['create_mode'], entry.get('reason_code'))
        self.assertTrue(entry['can_create'], entry.get('reason_code'))
        self.assertEqual(entry['action_id'], self.env.ref(declared['action_xmlid']).id)
        self.assertEqual(entry['menu_id'], self.env.ref(declared['menu_xmlid']).id)
        self.assertEqual(entry['scene_key'], 'entry.' + declared['menu_xmlid'])
        self.assertEqual({key: entry['default_vals'].get(key) for key in declared['default_vals']},
                         declared['default_vals'])
        cascade = UiContractV2Handler(env, su_env=env['ir.model'].sudo().env).handle({
            'source_type': 'scene_contract', 'scene_key': entry['scene_key'],
            'view_type': 'form', 'render_profile': 'create',
            'client_type': 'web_pc', 'delivery_profile': 'full',
            'accepted_contract_versions': ['2.7.x'],
            'client_contract_capabilities': list(WEB_CLIENT_CONTRACT_CAPABILITIES),
        })
        self.assertTrue(cascade.ok, cascade.error)
        self.assertEqual(cascade.data['pageInfo']['model'], action.res_model)
        self.assertTrue(cascade.data['statusContract']['globalStatus']['effectiveRecordCapabilities']['create'])
        return 'published_scene_create_available'

    def _assert_installed_project_workflow_transitions(self, company):
        from odoo.tools.safe_eval import safe_eval

        view = self.env.ref('smart_construction_core.view_sc_product_project_lifecycle_form_v1')
        pause_button = ElementTree.fromstring(view.arch_db).find(".//button[@name='action_sc_pause']")
        self.assertIsNotNone(pause_button)
        project = self.env['project.project'].with_company(company).create({
            'name': 'Installed lifecycle and plan workflow fact', 'company_id': company.id,
        })
        workflow = project.env['sc.workflow.contract.service']

        for approved in (False, True):
            if approved:
                project.action_sc_submit()
            self.assertEqual(project.lifecycle_state, 'draft')
            self.assertEqual(project.sc_approval_state, 'approved' if approved else 'draft')
            self.assertEqual(safe_eval(pause_button.attrib['invisible'], {
                'lifecycle_state': project.lifecycle_state,
                'sc_approval_state': project.sc_approval_state,
            }), not approved)
            pause = next(action for action in workflow.describe_record(project)['availableActions']
                         if action['key'] == 'pause')
            self.assertEqual(pause['method'], 'action_sc_pause')
            self.assertEqual(pause['enabled'], approved)
            if not approved:
                self.assertEqual(pause['reason_code'], 'PROJECT_INITIATION_NOT_APPROVED')
                with self.assertRaises(UserError):
                    project.action_sc_pause()

        plan = project.env['sc.plan'].create({'name': 'First release plan', 'project_id': project.id})
        report = project.env['sc.plan.report'].create({'plan_id': plan.id, 'progress_rate': 30})
        self.assertTrue(report.action_submit())
        self.assertEqual(report.state, 'accepted')
        self.assertTrue(report.approved_date)
        with self.assertRaises(UserError) as rejected:
            report.action_submit()
        self.assertEqual(rejected.exception.sc_guard_details['code'], 'PLAN_REPORT_INVALID_TRANSITION')
        self.assertEqual((report.state, report.progress_rate), ('accepted', 30))
        project.action_sc_pause()
        self.assertEqual(project.lifecycle_state, 'paused')

    def _assert_project_manager_payment_form_authority(self, company):
        menu_key = 'smart_construction_core.menu_sc_user_payment_apply'
        menu = self.env.ref(menu_key)
        action = menu.action
        role = self.env.ref('smart_construction_core.group_sc_role_project_manager')
        data_group = self.env.ref('smart_core.group_smart_core_non_customer_data_user')
        user = self.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'Payment application project lead', 'login': 'payment-application-project-lead',
            'company_id': company.id, 'company_ids': [(6, 0, company.ids)],
            'groups_id': [(6, 0, (self.env.ref('base.group_user') | role | data_group).ids)],
        })
        project = self.env['project.project'].with_company(company).create({
            'name': 'Payment application project', 'company_id': company.id, 'user_id': user.id,
        })
        partner = self.env['res.partner'].create({'name': 'Payment application counterparty'})
        draft = self.env[action.res_model].with_company(company).create({
            'type': 'pay', 'project_id': project.id, 'partner_id': partner.id, 'amount': 100,
        })
        env = draft.with_user(user).with_context(allowed_company_ids=company.ids).env
        request = {
            'op': 'model', 'model': action.res_model, 'action_id': action.id,
            'menu_id': menu.id, 'scene_key': 'entry.' + menu_key, 'view_type': 'form',
            'client_type': 'web_pc', 'delivery_profile': 'full',
            'accepted_contract_versions': ['2.7.x'],
            'client_contract_capabilities': list(WEB_CLIENT_CONTRACT_CAPABILITIES),
        }
        for profile, expected_capability, record in (('create', 'create', 0), ('edit', 'write', draft.id)):
            with self.subTest(profile=profile):
                form = UiContractV2Handler(env, su_env=env['ir.model'].sudo().env).handle({
                    **request, 'record_id': record, 'render_profile': profile,
                })
                self.assertTrue(form.ok, form.error)
                status = form.data['statusContract']['globalStatus']
                self.assertEqual(status['effectiveRenderProfile'], profile, status)
                self.assertTrue(status['effectiveRecordCapabilities'][expected_capability], status)

    def _assert_supplier_uses_native_payable_default(self, company):
        from odoo.addons.smart_core.handlers.api_data import ApiDataHandler

        menu_key = 'smart_construction_core.menu_sc_supplier_partner'
        menu = self.env.ref(menu_key)
        role = self.env.ref('smart_construction_core.group_sc_role_partner_manager')
        data_group = self.env.ref('smart_core.group_smart_core_non_customer_data_user')
        user = self.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'Supplier profile maintainer', 'login': 'supplier-profile-maintainer',
            'company_id': company.id, 'company_ids': [(6, 0, company.ids)],
            'groups_id': [(6, 0, (self.env.ref('base.group_user') | role | data_group).ids)],
        })
        supplier = self.env['res.partner'].with_user(user).with_context(allowed_company_ids=company.ids)
        env = supplier.env
        field_name = 'property_account_payable_id'
        form = UiContractV2Handler(env, su_env=env['ir.model'].sudo().env).handle({
            'op': 'model', 'model': supplier._name, 'action_id': menu.action.id, 'menu_id': menu.id,
            'scene_key': 'entry.' + menu_key, 'view_type': 'form', 'render_profile': 'create',
            'client_type': 'web_pc', 'delivery_profile': 'full',
            'accepted_contract_versions': ['2.7.x'],
            'client_contract_capabilities': list(WEB_CLIENT_CONTRACT_CAPABILITIES),
        })
        self.assertTrue(form.ok, form.error)
        nodes = list(form.data['layoutContract']['containerTree'])
        while nodes:
            node = nodes.pop()
            self.assertNotEqual(node.get('name'), field_name, 'supplier maintainer received accounting input')
            nodes.extend(node.get('children') or [])
        self.assertTrue(form.data['statusContract']['globalStatus']['effectiveRecordCapabilities']['create'])

        def save_supplier(name):
            result = ApiDataHandler(env).run(payload={'params': {
                'op': 'create', 'model': supplier._name, 'vals': {'name': name},
                'context': {'default_supplier_rank': 1, 'default_is_company': True},
            }})
            self.assertIsInstance(result, tuple, result)
            record = self.env[supplier._name].with_company(company).browse(result[0]['id'])
            self.assertGreater(record.supplier_rank, 0)
            return record

        saved_without_account = save_supplier('Supplier with no company payable configured')
        self.assertFalse(saved_without_account[field_name])
        payable = self.env['account.account'].with_company(company).create({
            'name': 'Company default payable', 'code': '299001', 'company_id': company.id,
            'account_type': 'liability_payable', 'reconcile': True,
        })
        self.env['ir.property']._set_default(field_name, supplier._name, payable, company=company)
        saved_with_default = save_supplier('Supplier using company default payable')
        self.assertEqual(saved_with_default[field_name], payable)

    def _assert_form_onchange_authorization(self):
        from odoo.addons.smart_core.handlers.api_onchange import ApiOnchangeHandler

        view = self.env.ref('smart_construction_core.view_business_role_version_form')
        model = self.env[view.model]
        native = view._get_combined_arch().xpath('.//field[@name="description"]')
        self.assertEqual([node.get('readonly') for node in native], ["state != 'draft'"])
        stable = model.search([('state', '=', 'published'), ('company_id', '=', self.env.company.id)], limit=1)
        self.assertTrue(stable)
        working = model.create({'role_id': stable.role_id.id, 'description': 'Onchange projection fact'})

        for record, draft, expected in (
            (stable, 'draft', (True, 'read')),
            (working, 'published', (False, 'edit')),
        ):
            with self.subTest(state=record.state):
                response = ApiOnchangeHandler(self.env).run(payload={'params': {
                    'model': model._name, 'res_id': record.id, 'view_id': view.id,
                    'values': {'description': 'Presentation change', 'state': draft},
                    'changed_fields': ['description', 'state'], 'include_v2_patch': True,
                }})
                self.assertTrue(response.get('ok'), response)
                [row] = [
                    row for row in response['unified_page_patch_v2']['statusPatch']['widgetStatus']
                    if row['widgetId'].startswith('field.description.occ.')
                ]
                self.assertEqual((row['readonly'], row['auth']), expected)
                self.assertEqual(response['data']['applied_fields'], [] if expected[0] else ['description'])
                self.assertNotIn('state', response['data']['patch'])

    def _assert_payment_funding_advisory_projection(self):
        from ..services.baseline_readiness import build_readiness
        from ..services.payment_request_action_projection import PaymentActionProjection
        from ..services.payment_request_work_item_service import PaymentRequestWorkItemService

        project = self.env['project.project'].create({
            'name': 'Payment funding advisory fact', 'company_id': self.env.company.id,
            'funding_enabled': False,
        })
        partner = self.env['res.partner'].create({'name': 'Payment advisory counterparty'})
        contract = self.env['construction.contract'].create({
            'subject': 'Payment advisory basis', 'type': 'in',
            'project_id': project.id, 'partner_id': partner.id,
        })
        payment = self.env['payment.request'].create({
            'name': 'Payment funding advisory fact', 'type': 'pay', 'project_id': project.id,
            'partner_id': partner.id, 'amount': 100,
        })
        self.env['payment.request.line'].create({
            'request_id': payment.id, 'legacy_line_id': 'funding-advisory-line',
            'legacy_parent_id': 'funding-advisory-parent', 'contract_id': contract.id,
            'amount': 100, 'current_pay_amount': 100,
        })
        payment.write({'contract_id': contract.id})
        self.assertFalse(project.is_funding_ready())
        reason_code = 'P0_PAYMENT_FUNDING_NOT_READY'
        reason = '项目未满足资金承载条件'
        hint = '请先完成项目资金承载设置后再提交付款申请'
        config = self.env['ir.config_parameter'].sudo()
        config.set_param('sc.payment.force_block_all', 'False')
        policy_key = 'sc.payment.force_block.' + reason_code.lower()
        spec = {'key': 'submit', 'method': 'action_submit', 'allowed_states': ['draft']}

        for force_block in (False, True):
            with self.subTest(force_block=force_block):
                config.set_param(policy_key, str(force_block))
                readiness = build_readiness(self.env, payment._name, payment.id)
                [check] = [row for row in readiness['checks'] if row['reason_code'] == reason_code]
                rule = PaymentActionProjection(self.env)._action_entry(payment, spec)
                [advisory] = [row for row in rule['advisory_warnings'] if row['reason_code'] == reason_code]
                self.assertEqual(check['status'], 'blocked' if force_block else 'warning')
                self.assertEqual(check['next_step'], hint)
                payment.invalidate_recordset(['submission_readiness_display'])
                display = payment.submission_readiness_display
                self.assertEqual(display.count(reason), 1, display)
                self.assertEqual(display.count(hint), 1, display)
                self.assertEqual(advisory['reasons'], [reason])
                self.assertEqual(advisory['hints'], [hint])
                self.assertEqual(advisory['force_block_enabled'], force_block)
                self.assertEqual(rule['allowed'], not force_block)
                workspace = PaymentRequestWorkItemService(self.env, params={'project_id': project.id})
                self.assertEqual([action['key'] for action in workspace._allowed_actions(payment)],
                                 [] if force_block else ['submit'])
                if force_block:
                    with self.assertRaisesRegex(UserError, reason_code):
                        payment.action_submit()
                    self.assertEqual(payment.state, 'draft')
                else:
                    self.assertIn(advisory['message'], rule['warning_message'])
                    self.assertNotIn('被拒绝', advisory['message'])
                    self.assertEqual(advisory['message'], check['message'])

        company = self.env['sc.tenant.company.registration']._create_non_customer_space(
            tenant_key='payment-work-item-eligibility', purpose='test', company_name='Payment work item eligibility',
        ).company_id
        reader_project = self.env['project.project'].with_company(company).create({
            'name': 'Payment work item eligibility project', 'company_id': company.id,
        })
        reader_payment = self.env['payment.request'].with_company(company).create({
            'name': 'Payment work item eligibility draft', 'type': 'pay',
            'project_id': reader_project.id, 'partner_id': partner.id, 'amount': 100,
        })
        groups = (
            self.env.ref('base.group_user')
            | self.env.ref('smart_construction_core.group_sc_role_executive')
            | self.env.ref('smart_core.group_smart_core_non_customer_data_user')
        )
        reviewer = self.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'Payment work item reviewer fact', 'login': 'payment-work-item-reviewer-fact',
            'company_id': company.id, 'company_ids': [(6, 0, company.ids)],
            'groups_id': [(6, 0, groups.ids)],
        })
        reviewer_payment = reader_payment.with_user(reviewer).with_context(allowed_company_ids=company.ids)
        self.assertFalse(reviewer_payment._has_submit_access())
        reader_workspace = PaymentRequestWorkItemService(
            reviewer_payment.env, params={'project_id': reader_project.id},
        )
        self.assertIn(reader_payment.id, reader_workspace._search([('id', '=', reader_payment.id)]).ids)
        with patch.object(reader_workspace._action_handler, '_evaluate_prerequisites') as prerequisites:
            self.assertEqual(reader_workspace._todo(), [])
        prerequisites.assert_not_called()

        workspace = PaymentRequestWorkItemService(self.env, params={'project_id': project.id})
        with patch.object(
            workspace._action_handler, '_evaluate_prerequisites',
            side_effect=AccessError('Protected payment prerequisite'),
        ) as protected_prerequisite:
            rows = workspace._initiated()
        protected_prerequisite.assert_called_once()
        row = next(item for item in rows if item['target']['record_id'] == payment.id)
        self.assertEqual((row['state']['key'], row['actions']), ('draft', []))

    def _assert_authorized_related_field_projections(self):
        from odoo.addons.smart_core.handlers.api_data import ApiDataHandler
        from odoo.addons.smart_core.handlers.chatter_attachment_delete import ChatterAttachmentDeleteHandler

        project = self.env['project.project'].create({'name': 'Related field projection project'})
        bid = self.env['tender.bid'].with_context(tracking_disable=True).create({
            'tender_name': 'Related field projection bid', 'project_id': project.id,
        })
        names = {'tech_attachment_ids': 'Technical bid file', 'biz_attachment_ids': 'Business bid file'}
        attachments = self.env['ir.attachment'].create([
            {'name': name, 'res_model': bid._name, 'res_id': bid.id} for name in names.values()
        ])
        bid.write({field: [(4, file.id)] for field, file in zip(names, attachments)})
        expected = {field: [{'id': file.id, 'label': file.name}] for field, file in zip(names, attachments)}

        def rows(**params):
            response = ApiDataHandler(self.env).run(payload={'params': params})
            self.assertIsInstance(response, tuple, response)
            return response[0]['records']

        for selector in (
            {'op': 'read', 'ids': [bid.id]},
            {'op': 'list', 'domain': [('id', '=', bid.id)]},
        ):
            [row] = rows(model=bid._name, fields=list(names), **selector)
            self.assertEqual(row['__display_values'], expected)
            [tech] = rows(model=bid._name, fields=['tech_attachment_ids'], **selector)
            self.assertEqual(tech['__display_values'], {'tech_attachment_ids': expected['tech_attachment_ids']})

        technical, business = attachments
        bid.write({'award_source_attachment_id': business.id})
        [before] = rows(model=bid._name, fields=['_sc_record_version'], op='read', ids=[bid.id])
        params = {
            'model': bid._name, 'res_id': bid.id, 'return_fields': list(names),
            'if_match': before['_sc_record_version'],
        }
        rejected = ChatterAttachmentDeleteHandler(self.env).run(payload={'params': {
            **params, 'attachment_id': business.id,
        }})
        self.assertEqual(rejected['error']['reason_code'], 'ATTACHMENT_IN_USE')
        self.assertEqual(bid.award_source_attachment_id, business)
        native_field = bid._fields['tech_attachment_ids']
        with patch.object(native_field, 'domain', [('id', '=', False)]):
            bid.invalidate_recordset(['tech_attachment_ids'])
            self.assertFalse(bid.tech_attachment_ids)
            hidden = ChatterAttachmentDeleteHandler(self.env).run(payload={'params': {
                **params, 'attachment_id': technical.id,
            }})
            self.assertEqual(hidden['error']['code'], 403)
        bid.invalidate_recordset(['tech_attachment_ids'])
        self.assertEqual(bid.tech_attachment_ids, technical)

        # A second request has a separate transaction clock in Odoo.
        # This isolated selector retains one TransactionCase transaction.
        next_request_time = self.env.cr.now() + timedelta(seconds=1)
        with patch.object(self.env.cr, 'now', return_value=next_request_time):
            deleted = ChatterAttachmentDeleteHandler(self.env).run(payload={'params': {
                **params, 'attachment_id': technical.id,
            }})
        self.assertIsInstance(deleted, tuple, deleted)
        receipt = deleted[0]['parent_record']
        self.assertEqual(receipt['effect'], 'versioned_parent_link')
        self.assertEqual(receipt['record']['tech_attachment_ids'], [])
        self.assertEqual(receipt['record']['biz_attachment_ids'], [business.id])
        self.assertNotEqual(receipt['record_version'], params['if_match'])
        self.assertFalse(technical.exists())

        message = self.env['mail.message'].create({
            'model': bid._name, 'res_id': bid.id, 'message_type': 'notification', 'body': 'Reference projection fact',
        })
        notification = self.env['mail.notification'].create({
            'mail_message_id': message.id, 'res_partner_id': self.env.user.partner_id.id,
            'notification_type': 'inbox', 'notification_status': 'sent',
        })
        reference = 'sc_source_res_id'
        model_field = notification._fields[reference].model_field
        self.assertEqual(model_field, 'sc_source_model')
        for selector in (
            {'op': 'read', 'ids': [notification.id]},
            {'op': 'list', 'domain': [('id', '=', notification.id)]},
        ):
            [row] = rows(model=notification._name, fields=[reference], **selector)
            self.assertEqual((row[reference], row[model_field]), (bid.id, bid._name))

    def _assert_attachment_upload_parent_receipt(self):
        from odoo.addons.smart_core.handlers.api_data import ApiDataHandler
        from odoo.addons.smart_core.handlers.chatter_attachment_delete import ChatterAttachmentDeleteHandler
        from odoo.addons.smart_core.handlers.file_upload import FileUploadHandler

        menu = self.env.ref('smart_construction_core.menu_sc_user_payment_apply')
        action = menu.action
        self.assertEqual(action.res_model, 'payment.request')
        project = self.env['project.project'].create({'name': 'Attachment receipt project'})
        partner = self.env['res.partner'].create({'name': 'Attachment receipt partner'})
        currency = self.env['res.currency'].create({
            'name': 'ZQX', 'symbol': 'ZQX', 'rounding': 1.0,
        })
        payment = self.env[action.res_model].create({
            'name': 'Attachment receipt fact', 'type': 'pay', 'project_id': project.id,
            'partner_id': partner.id, 'amount': 100, 'state': 'draft', 'currency_id': currency.id,
        })
        self.assertEqual(payment.currency_id.decimal_places, 0)
        self.assertEqual(payment._fields['attachment_ids'].comodel_name, 'ir.attachment')
        contract = UiContractV2Handler(self.env).handle({
            'op': 'model', 'model': payment._name, 'action_id': action.id, 'menu_id': menu.id,
            'scene_key': 'entry.smart_construction_core.menu_sc_user_payment_apply',
            'view_type': 'form', 'record_id': payment.id, 'render_profile': 'edit',
            'client_type': 'web_pc', 'delivery_profile': 'full',
            'accepted_contract_versions': ['2.7.x'],
            'client_contract_capabilities': list(WEB_CLIENT_CONTRACT_CAPABILITIES),
        })
        if hasattr(contract, 'to_legacy_dict'):
            contract = contract.to_legacy_dict()
        self.assertTrue(contract.get('ok', True), contract.get('error'))
        pending = list(contract['data']['layoutContract']['containerTree'])
        monetary_descriptors = []
        while pending:
            node = pending.pop()
            pending.extend(node.get('children') or [])
            monetary_descriptors.extend(
                widget['fieldDescriptor']
                for widget in node.get('widgetList') or []
                if widget.get('fieldCode') == 'amount' and widget.get('fieldDescriptor')
            )
        self.assertTrue(monetary_descriptors, 'installed payment form must publish amount')
        for descriptor in monetary_descriptors:
            self.assertEqual(descriptor['currencyField'], payment._fields['amount'].currency_field)
            self.assertEqual(descriptor['digits'], [16, payment.currency_id.decimal_places])
        policy = contract['data']['actionContract']['surfacePolicies']['attachment_upload_parent_write']
        self.assertEqual(policy, {
            'intent': 'file.upload', 'effect': 'versioned_parent_link', 'field': 'attachment_ids',
            'receipt_field': 'parent_record', 'version_policy': 'recordVersionPolicy',
        })
        version_policy = contract['data']['runtimeContract'][policy['version_policy']]
        request = {
            'model': payment._name, 'res_id': payment.id, 'name': 'receipt.txt',
            'mimetype': 'text/plain', 'data': 'SGVsbG8=',
            version_policy['receipt']['fields_param']: [policy['field']],
        }

        def read_version():
            response = ApiDataHandler(self.env).run(payload={'params': {
                'op': 'read', 'model': payment._name, 'ids': [payment.id],
                'fields': [policy['field'], version_policy['token_field']],
            }})
            self.assertIsInstance(response, tuple, response)
            return response[0]['records'][0][version_policy['token_field']]

        # TransactionCase uses the same xmin and transaction timestamp for
        # fixture creation and upload. Establish an older parent revision so
        # a link-table-only change cannot satisfy the version assertion.
        payment.flush_recordset(['write_date'])
        self.env.cr.execute(
            "UPDATE payment_request SET write_date = write_date - interval '1 second' WHERE id = %s",
            (payment.id,),
        )
        payment.invalidate_recordset(['write_date'], flush=False)
        before = read_version()
        request[version_policy['request_param']] = before
        result = FileUploadHandler(self.env).run(payload={'params': request})
        self.assertTrue(result.get('ok'), result)
        receipt = result['data'][policy['receipt_field']]
        self.assertEqual(receipt['effect'], policy['effect'])
        self.assertEqual(receipt['record']['attachment_ids'], [result['data']['id']])
        self.assertEqual(receipt['field_results'], [{'status': 'available'}])
        self.assertNotEqual(receipt['record_version'], before)
        self.assertEqual(receipt['record_version'], read_version())
        rejection = FileUploadHandler(self.env).run(payload={'params': request})
        self.assertEqual(rejection['error']['reason_code'], 'RECORD_VERSION_CONFLICT')
        self.assertEqual(payment.attachment_ids.ids, [result['data']['id']])
        self.assertEqual(self.env['ir.attachment'].search([
            ('res_model', '=', payment._name), ('res_id', '=', payment.id),
        ]).ids, [result['data']['id']])
        self._assert_attachment_timeline_paging(payment, result['data']['id'], contract['data'])

        delete_policy = contract['data']['actionContract']['surfacePolicies']['attachment_delete_parent_write']
        self.assertEqual(delete_policy, {
            'intent': ChatterAttachmentDeleteHandler.INTENT_TYPE, 'effect': 'versioned_parent_link',
            'relation_scope': 'native_parent_attachment_relations', 'receipt_field': 'parent_record',
            'reference_conflict_reason_code': 'ATTACHMENT_IN_USE',
            'version_check': {key: version_policy[key] for key in (
                'token_field', 'request_param', 'scope', 'conflict_reason_code', 'receipt',
            )},
        })
        readonly = UiContractV2Handler(self.env).handle({
            'op': 'model', 'model': payment._name, 'action_id': action.id, 'menu_id': menu.id,
            'scene_key': 'entry.smart_construction_core.menu_sc_user_payment_apply',
            'view_type': 'form', 'record_id': payment.id, 'render_profile': 'readonly',
            'client_type': 'web_pc', 'delivery_profile': 'full',
            'accepted_contract_versions': ['2.7.x'],
            'client_contract_capabilities': list(WEB_CLIENT_CONTRACT_CAPABILITIES),
        })
        if hasattr(readonly, 'to_legacy_dict'):
            readonly = readonly.to_legacy_dict()
        self.assertTrue(readonly.get('ok', True), readonly.get('error'))
        self.assertNotIn('recordVersionPolicy', readonly['data']['runtimeContract'])
        self.assertEqual(
            readonly['data']['actionContract']['surfacePolicies']['attachment_delete_parent_write'], delete_policy,
        )
        attachment_id = result['data']['id']
        attachment_model = self.env['ir.attachment']
        delete_version = delete_policy['version_check']
        token_param = delete_version['request_param']
        # Distinct requests commit in separate transactions. This selector uses
        # one TransactionCase, so give the delete a genuinely older baseline.
        payment.flush_recordset(['write_date'])
        self.env.cr.execute(
            "UPDATE payment_request SET write_date = write_date - interval '2 seconds' WHERE id = %s",
            (payment.id,),
        )
        payment.invalidate_recordset(['write_date'], flush=False)
        delete_baseline = read_version()
        params = {
            'model': payment._name, 'res_id': payment.id, 'attachment_id': attachment_id,
            delete_version['receipt']['fields_param']: [policy['field']],
            token_param: receipt['record_version'],
        }

        def delete(**kwargs):
            return ChatterAttachmentDeleteHandler(self.env).run(payload={'params': {**params, **kwargs}})

        stale_delete = delete()
        self.assertEqual(stale_delete['error']['reason_code'], 'RECORD_VERSION_CONFLICT')
        self.assertTrue(attachment_model.browse(attachment_id).exists())
        self.assertEqual(payment.attachment_ids.ids, [attachment_id])
        result = delete(**{token_param: delete_baseline})
        self.assertIsInstance(result, tuple, result)
        self.assertEqual(result[0]['result'], {'attachment_id': attachment_id, 'deleted': True})
        parent = result[0][delete_policy['receipt_field']]
        self.assertEqual(parent['effect'], delete_policy['effect'])
        self.assertEqual(parent['record'], {'id': payment.id, 'attachment_ids': []})
        self.assertEqual(parent['field_results'], [{'status': 'available'}])
        self.assertNotEqual(parent['record_version'], delete_baseline)
        self.assertEqual(parent['record_version'], read_version())
        self.assertFalse(attachment_model.browse(attachment_id).exists())
        self.assertFalse(payment.attachment_ids)

        standalone = attachment_model.create({
            'name': 'Direct attachment only', 'res_model': payment._name, 'res_id': payment.id,
        })
        standalone_receipt = delete(attachment_id=standalone.id, **{token_param: parent['record_version']})
        self.assertIsInstance(standalone_receipt, tuple, standalone_receipt)
        self.assertEqual(standalone_receipt[0]['parent_record'], {'effect': 'attachment_only'})
        self.assertEqual(read_version(), parent['record_version'])
        self.assertFalse(standalone.exists())

        from odoo.addons.smart_core.handlers.chatter_timeline import ChatterTimelineHandler

        locked = attachment_model.create({
            'name': 'Submitted payment attachment', 'res_model': payment._name, 'res_id': payment.id,
        })
        payment.write({'attachment_ids': [(4, locked.id)]})
        # This isolated fixture establishes the already-submitted record fact
        # without exercising the unrelated payment approval workflow.
        payment.flush_recordset(['state'])
        self.env.cr.execute("UPDATE payment_request SET state = 'submit' WHERE id = %s", (payment.id,))
        payment.invalidate_recordset(['state'], flush=False)
        timeline = ChatterTimelineHandler(self.env).run(payload={'params': {
            'model': payment._name, 'res_id': payment.id, 'scope': 'attachments', 'limit': 40,
        }})
        self.assertIsInstance(timeline, tuple, timeline)
        [item] = [row for row in timeline[0]['items'] if row['id'] == locked.id]
        self.assertFalse(item['attachment']['can_delete'])
        denial = delete(attachment_id=locked.id, context={'allow_payment_business_fact_write': True},
                        **{token_param: read_version()})
        self.assertEqual(denial['error']['code'], 403)
        self.assertEqual(payment.attachment_ids, locked)


    def _assert_attachment_timeline_paging(self, payment, uploaded_id, contract):
        from odoo.addons.smart_core.handlers.chatter_timeline import ChatterTimelineHandler

        policy = contract['actionContract']['surfacePolicies']['attachment_timeline_paging']
        self.assertEqual(policy, {
            'intent': 'chatter.timeline', 'scope': 'attachments',
            'order': 'effective_creation_time_desc_id_desc',
            'anchor_param': 'attachment_page_anchor', 'next_anchor_field': 'next_attachment_page_anchor',
            'changed_reason_code': 'ATTACHMENT_PAGE_CHANGED', 'changed_action': 'reload_first_page',
        })
        attachment_model = self.env['ir.attachment']
        more = attachment_model.create([
            {'name': f'Page fixture {number}', 'res_model': payment._name, 'res_id': payment.id}
            for number in range(3)
        ])
        first_id, tie_low, tie_high, last_id = uploaded_id, more[0].id, more[1].id, more[2].id
        # The lowest ID is most recent. A legacy row ties a dated row.
        for attachment_id, created, written in (
            (first_id, '2026-01-04 12:00:00', '2026-01-04 12:00:00'),
            (tie_low, None, '2026-01-03 12:00:00'),
            (tie_high, '2026-01-03 12:00:00', '2026-01-03 12:00:00'),
            (last_id, '2026-01-02 12:00:00', '2026-01-02 12:00:00'),
        ):
            self.env.cr.execute(
                'UPDATE ir_attachment SET create_date = %s, write_date = %s WHERE id = %s',
                (created, written, attachment_id),
            )
        attachment_model.browse([uploaded_id, *more.ids]).invalidate_recordset(['create_date', 'write_date'], flush=False)
        params = {'model': payment._name, 'res_id': payment.id, 'scope': policy['scope'], 'limit': 2}

        def read_page(**paging):
            return ChatterTimelineHandler(self.env).run(payload={'params': {**params, **paging}})

        first = read_page()
        self.assertIsInstance(first, tuple, first)
        first = first[0]
        self.assertEqual([row['id'] for row in first['items']], [first_id, tie_high])
        continuation = {
            'offset': first['paging']['next_offset'],
            policy['anchor_param']: first['paging'][policy['next_anchor_field']],
        }
        second = read_page(**continuation)
        self.assertIsInstance(second, tuple, second)
        self.assertEqual([row['id'] for row in second[0]['items']], [tie_low, last_id])
        self.assertEqual(second[0]['counts']['attachments'], 4)
        self.assertFalse(second[0]['paging']['has_more'])

        # Keeping the count constant does not make a moved prefix safe to reuse.
        self.env.cr.execute(
            'UPDATE ir_attachment SET create_date = %s WHERE id = %s',
            ('2026-01-05 12:00:00', last_id),
        )
        attachment_model.browse(last_id).invalidate_recordset(['create_date'], flush=False)
        stale = read_page(**continuation)
        self.assertEqual(stale['error']['reason_code'], policy['changed_reason_code'])
        self.assertEqual(stale['code'], 409)
        self.assertNotIn('items', stale)

    def _assert_installed_tax_quick_create_contract(self):
        from odoo.addons.smart_core.core.native_relation_context import load_relation_view, relation_fields
        from odoo.addons.smart_core.handlers.api_data import ApiDataHandler

        menu = self.env.ref('smart_construction_core.menu_sc_p1_daily_contract')
        action = menu.action
        parent = self.env[action.res_model]
        tax_field = parent._fields['tax_id']
        company = self.env.company
        role = self.env.ref('smart_construction_core.group_sc_role_contract_admin')
        actor = self.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'Contract tax quick create fact', 'login': 'contract-tax-quick-create-fact',
            'company_id': company.id, 'company_ids': [(6, 0, company.ids)],
            'groups_id': [(6, 0, [self.env.ref('base.group_user').id, role.id])],
        })
        parent = parent.with_user(actor)
        env = parent.env
        view_id = self.env.ref('smart_construction_core.view_sc_general_contract_form').id
        native_fields = dict(relation_fields(load_relation_view(parent, view_id)))
        tax_locators = {path for path, field in native_fields.items() if field.get('name') == 'tax_id'}
        self.assertTrue(tax_locators, 'installed contract form must contain tax_id')
        contract = UiContractV2Handler(env, su_env=env['ir.model'].sudo().env).handle({
            'op': 'model', 'model': parent._name, 'action_id': action.id, 'menu_id': menu.id,
            'scene_key': 'entry.smart_construction_core.menu_sc_p1_daily_contract',
            'view_type': 'form', 'render_profile': 'create',
            'client_type': 'web_pc', 'delivery_profile': 'full',
            'accepted_contract_versions': ['2.7.x'],
            'client_contract_capabilities': list(WEB_CLIENT_CONTRACT_CAPABILITIES),
        })
        if hasattr(contract, 'to_legacy_dict'):
            contract = contract.to_legacy_dict()
        self.assertTrue(contract.get('ok', True), contract.get('error'))
        contract = contract['data']
        pending = list(contract['layoutContract']['containerTree'])
        tax_nodes = []
        while pending:
            node = pending.pop()
            pending.extend(node.get('children') or [])
            if node.get('type') == 'field' and node.get('name') == 'tax_id':
                tax_nodes.append(node)
        self.assertEqual(len(tax_nodes), 1, {'page': contract['pageInfo'], 'tax_nodes': tax_nodes})
        node = tax_nodes[0]
        identity = node['nativeIdentity']
        self.assertTrue(identity['authoritative'], identity)
        self.assertEqual(identity['viewId'], view_id, identity)
        self.assertIn(identity['nativeLocator'], tax_locators)
        info = node['fieldInfo']
        quick = info.get('relationQuickCreate')
        self.assertTrue(quick, {'identity': identity, 'fieldInfo': info,
                                'permissions': contract['statusContract']['globalStatus']})
        self.assertEqual((quick['model'], quick['match'], quick['match_field'], quick['normalization']),
                         (tax_field.comodel_name, 'exact_value', 'amount', 'contract_tax_percentage'))
        self.assertEqual(quick['source'], {
            'model': parent._name, 'record_id': 0, 'field': tax_field.name,
            'occurrence_key': identity['occurrenceKey'], 'kind': 'menu',
            'action_id': action.id, 'menu_id': menu.id,
        })
        relation_entry = info.get('relation_entry') or info['relationEntry']
        self.assertEqual(relation_entry['default_vals']['company_id'], company.id)

        request = {'op': quick['operation'], 'model': quick['model'], 'source': quick['source']}
        def execute(keyword):
            result = ApiDataHandler(env).run(payload={'params': {**request, 'keyword': keyword}})
            self.assertIsInstance(result, tuple, result)
            return result[0]

        created = execute('17.4321%')
        self.assertEqual(created['outcome'], 'created', created)
        matched = execute(' 17.432100 ')
        self.assertEqual((matched['id'], matched['outcome']), (created['id'], 'matched'))
        tax = env[tax_field.comodel_name].browse(created['id'])
        self.assertEqual(tax.company_id, company)
        self.assertAlmostEqual(tax.amount, 17.4321, places=4)

    def _assert_installed_relation_origin_contract(self):
        if self.env.ref("smart_construction_scene.action_sc_enterprise_scenario_activation", raise_if_not_found=False):
            self._ensure_published_scenario_fixture()
        menu = self.env.ref('smart_construction_core.menu_sc_project_project')
        action = menu.action
        role = self.env.ref('smart_construction_core.group_sc_role_operation_user')
        actor = self.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'Relation origin fact', 'login': 'relation-origin-fact',
            'company_id': self.env.company.id, 'company_ids': [(6, 0, self.env.company.ids)],
            'groups_id': [(6, 0, [self.env.ref('base.group_user').id, role.id])],
        })
        partner = self.env['res.partner'].create({'name': 'Relation origin fact', 'customer_rank': 1})
        project = self.env[action.res_model].with_context(tracking_disable=True).create({
            'name': 'Relation origin fact', 'partner_id': partner.id, 'user_id': actor.id,
            'company_id': actor.company_id.id, 'operation_strategy': 'direct',
            'privacy_visibility': 'employees', 'owner_id': False, 'location': 'Ledger fixture',
        })
        self.assertEqual(project._fields['partner_id'].comodel_name, partner._name)
        scene_key = 'entry.smart_construction_core.menu_sc_project_project'
        actor_env = project.with_user(actor).env
        request = {
            'op': 'action_open', 'model': action.res_model, 'action_id': action.id, 'menu_id': menu.id,
            'scene_key': scene_key, 'view_type': 'form', 'render_profile': 'readonly',
            'record_id': project.id, 'client_type': 'web_pc', 'delivery_profile': 'full',
            'accepted_contract_versions': ['2.7.x'],
            'client_contract_capabilities': list(WEB_CLIENT_CONTRACT_CAPABILITIES),
        }
        result = UiContractV2Handler(actor_env, su_env=actor_env['ir.model'].sudo().env).handle(request)
        if hasattr(result, 'to_legacy_dict'):
            result = result.to_legacy_dict()
        self.assertTrue(result.get('ok', True), result.get('error'))
        contract = result['data']

        member_groups = (
            self.env.ref('base.group_user')
            | self.env.ref('smart_construction_core.group_sc_cap_project_read')
            | self.env.ref('smart_construction_core.group_sc_cap_business_initiator')
        )
        member = self.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'Project ledger detail fact', 'login': 'project-ledger-detail-fact',
            'company_id': project.company_id.id, 'company_ids': [(6, 0, project.company_id.ids)],
            'groups_id': [(6, 0, member_groups.ids)],
        })
        project.message_subscribe(partner_ids=member.partner_id.ids)
        member_env = project.with_user(member).env
        detail = UiContractV2Handler(member_env, su_env=member_env['ir.model'].sudo().env).handle(request)
        if hasattr(detail, 'to_legacy_dict'):
            detail = detail.to_legacy_dict()
        self.assertTrue(detail.get('ok', True), detail.get('error'))
        data = detail['data']
        self.assertEqual(data['statusContract']['globalStatus']['pageAuth'], 'read')
        main_data = data['dataContract']['mainData']
        self.assertEqual(main_data['id'], project.id)
        expected_targets = {
            'sc_stage_req_draft_owner': ('owner_id', False),
            'sc_stage_req_draft_location': ('location', True),
            'sc_stage_req_draft_manager': ('manager_or_user', True),
        }
        for xmlid, (field, _completed) in expected_targets.items():
            requirement = self.env.ref(f'smart_construction_core.{xmlid}')
            self.assertEqual(
                (requirement.active, requirement.required, requirement.lifecycle_state, requirement.target_field),
                (True, True, project.lifecycle_state, field),
            )
        self.assertEqual(main_data['sc_stage_required_total'], len(expected_targets))
        self.assertEqual(main_data['sc_stage_required_done'], sum(done for _, done in expected_targets.values()))

        nodes = list(contract['layoutContract']['containerTree'])
        occurrences = []
        candidates = []
        while nodes:
            node = nodes.pop()
            if node.get('type') == 'field':
                if node.get('name') == 'partner_id':
                    info = node.get('fieldInfo') or {}
                    entry = info.get('relation_entry') or info.get('relationEntry') or {}
                    candidates.append({
                        'identity': (node.get('nativeIdentity') or {}).get('occurrenceKey'),
                        'can_open': entry.get('can_open'), 'action': entry.get('action_id'),
                        'invisible': node.get('invisible'), 'modifiers': node.get('modifiers'),
                    })
                    if info.get('relation_origin'):
                        occurrences.append(node)
            else:
                nodes.extend(node.get('children') or [])
        self.assertTrue(occurrences, {
            'field': 'partner_id', 'occurrences': candidates, 'view': contract['pageInfo'].get('viewType'),
            'read': contract['statusContract']['globalStatus'].get('effectiveRecordCapabilities'),
            'scene_target': (contract.get('sceneEnvelope') or {}).get('nativeTarget'),
        })
        from odoo.addons.smart_core.core.unified_page_contract_v2_client import trim_unified_page_contract_v2
        compact = trim_unified_page_contract_v2(
            contract, client_type='harmony_h5', delivery_profile='mobile_compact',
        )
        nodes = list(compact['layoutContract']['containerTree'])
        delivered_ids = set()
        widget_owners = set()
        while nodes:
            delivered = nodes.pop()
            delivered_ids.add(delivered['containerId'])
            widget_owners.update(widget['ownerContainerId'] for widget in delivered.get('widgetList', []))
            nodes.extend(delivered.get('children') or [])
        self.assertGreater(compact['meta']['deliveryTrim']['omitted']['containers'], 0)
        self.assertLessEqual(widget_owners, delivered_ids)
        for node in occurrences:
            origin = node['fieldInfo']['relation_origin']
            self.assertEqual(origin['source'], {
                'kind': 'menu', 'action_id': action.id, 'menu_id': menu.id,
            })
            self.assertEqual((origin['model'], origin['record_id'], origin['field']),
                             (project._name, project.id, 'partner_id'))
            self.assertEqual(origin['occurrence_key'], node['nativeIdentity']['occurrenceKey'])
            target = origin['target']
            target_action = self.env['ir.actions.act_window'].browse(target['action_id']).exists()
            self.assertEqual((target['model'], target_action.res_model), (partner._name, partner._name))
            if target['menu_id']:
                self.assertEqual(self.env['ir.ui.menu'].browse(target['menu_id']).action, target_action)

        from odoo.addons.smart_core.handlers.route_authority_validate import RouteAuthorityValidateHandler
        result = RouteAuthorityValidateHandler(actor_env, su_env=actor_env['ir.model'].sudo().env).handle({
            'model': partner._name, 'record_id': partner.id, 'action_id': target['action_id'],
            'menu_id': target['menu_id'], 'route_path': f'/r/{partner._name}/{partner.id}',
            'access_mode': 'read', 'render_profile': 'readonly', 'relation_origin': origin,
        })
        self.assertTrue(result.ok, result.error)
        source = node['fieldInfo']['relationContext']
        self.assertEqual((source['model'], source['record_id'], source['field']),
                         (project._name, project.id, 'partner_id'))
        from odoo.addons.smart_core.core.native_relation_context import load_relation_view, occurrence_context
        root = load_relation_view(project.with_user(actor), source['view_id'])
        raw = occurrence_context(root, source['field'], source['locator'])
        self.assertEqual(ast.literal_eval(raw), node['fieldInfo']['context'])
        self.assertEqual(node['fieldInfo']['context'], {'res_partner_search_mode': 'customer'})

        from odoo.addons.smart_core.handlers.api_data import ApiDataHandler
        other = self.env['res.partner'].create({'name': 'Relation origin A', 'customer_rank': 0, 'is_company': True})
        query = {
            'op': 'list', 'model': 'res.partner', 'fields': ['id', 'name'],
            'domain': [('id', 'in', [partner.id, other.id])],
            'order': 'name asc', 'relation_context': source,
        }
        response = ApiDataHandler(actor_env).run(payload={'params': query})
        self.assertIsInstance(response, tuple, response)
        customer_rows, _ = response
        self.assertEqual([row['id'] for row in customer_rows['records']], [partner.id, other.id])
        outside = ApiDataHandler(actor_env).run(payload={
            'params': {**query, 'current_project_id': project.id + 1},
        })
        self.assertEqual(outside['error']['message'], 'RELATION_CONTEXT_DENIED')

        info = node['fieldInfo']
        entry = info.get('relation_entry') or info['relationEntry']
        execution = entry['search_dialog']['execution']
        self.assertTrue(execution['available'], execution)
        self.assertEqual(execution['source']['locator'], source['locator'])
        native_search = partner.with_user(actor).get_view(
            view_id=target_action.search_view_id.id or None, view_type='search',
        )
        self.assertEqual(execution['view_id'], native_search.get('id'))
        search_root = ElementTree.fromstring(native_search['arch'])

        def native_options(container, prefix='/search'):
            for index, current in enumerate(container):
                occurrence = f'{prefix}/{index}'
                if current.tag == 'filter':
                    yield occurrence, current
                elif current.tag == 'group':
                    yield from native_options(current, occurrence)

        options = list(native_options(search_root))
        people = [key for key, row in options if row.get('domain') == "[('is_company', '=', False)]"]
        companies = [key for key, row in options if row.get('domain') == "[('is_company', '=', True)]"]
        groupings = [
            (key + '/0', row.get('context')) for key, row in options
            if row.get('context') and 'group_by' in row.get('context')
        ]
        self.assertTrue(people and companies and groupings, (target_action.display_name, native_search['arch']))
        person, company = people[0], companies[0]
        group_id, group_context = groupings[0]
        group_field = ast.literal_eval(group_context)['group_by']
        self.assertFalse(execution['facets'], execution)
        search = {'source': execution['source'], 'view_token': execution['view_token'],
                  'filters': [{'id': person}], 'group_by': group_id}
        relation_query = {key: val for key, val in query.items() if key != 'relation_context'}
        handler = ApiDataHandler(actor_env)
        filtered = handler.run(payload={'params': {**relation_query, 'relation_search': search}})
        self.assertIsInstance(filtered, tuple, filtered)
        data, meta = filtered
        self.assertEqual([row['id'] for row in data['records']], [partner.id])
        self.assertEqual(meta['group_by_field'], group_field)
        self.assertEqual(sum(row['count'] for row in data['group_summary']), 1)
        self.assertEqual([value['id'] for group in data['grouped_rows'] for value in group['sample_rows']], [partner.id])
        self.assertTrue(all('domain' not in group for group in data['group_summary'] + data['grouped_rows']))
        self.assertEqual(data['relation_facets'], [])
        both = handler.run(payload={'params': {**relation_query, 'relation_search': {
            **search, 'filters': [{'id': person}, {'id': company}],
        }}})
        self.assertIsInstance(both, tuple, both)
        self.assertEqual({row['id'] for row in both[0]['records']}, {partner.id, other.id})
        people_rows = partner | self.env['res.partner'].create([
            {'name': f'Relation origin tail {index}', 'customer_rank': 1}
            for index in range(4)
        ])
        grouped_query = {
            **relation_query, 'domain': [('id', 'in', people_rows.ids)],
            'relation_search': search, 'group_page_size': 3,
        }
        first = handler.run(payload={'params': grouped_query})
        self.assertIsInstance(first, tuple, first)
        first_group, = first[0]['grouped_rows']
        self.assertEqual(first_group['total_count'], 5)
        self.assertTrue(first_group['page_has_next'])
        tail = handler.run(payload={'params': {
            **grouped_query, 'group_page_offsets': {first_group['group_key']: 3},
        }})
        self.assertIsInstance(tail, tuple, tail)
        tail_group, = tail[0]['grouped_rows']
        self.assertEqual((tail_group['page_applied_offset'], tail_group['sample_count']), (3, 2))
        self.assertFalse(tail_group['page_has_next'])
        self.assertEqual(
            {row['id'] for row in (*first_group['sample_rows'], *tail_group['sample_rows'])},
            set(people_rows.ids),
        )
        stale = handler.run(payload={'params': {**relation_query, 'relation_search': {
            **search, 'view_token': 'discarded',
        }}})
        self.assertEqual(stale['error']['reason_code'], 'RELATION_SEARCH_CHANGED')
        denied = handler.run(payload={'params': {
            **relation_query, 'current_project_id': project.id + 1, 'relation_search': search,
        }})
        self.assertEqual(denied['error']['reason_code'], 'RELATION_SEARCH_SOURCE_DENIED')

        contract_view = self.env.ref('smart_construction_core.view_construction_contract_income_form')
        income_model = self.env[contract_view.model]
        result = UiContractV2Handler(self.env, su_env=self.env['ir.model'].sudo().env).handle({
            'op': 'model', 'model': income_model._name, 'view_id': contract_view.id,
            'view_type': 'form', 'render_profile': 'create',
            'client_type': 'web_pc', 'delivery_profile': 'full',
            'accepted_contract_versions': ['2.7.x'],
            'client_contract_capabilities': list(WEB_CLIENT_CONTRACT_CAPABILITIES),
        })
        self.assertTrue(result.ok, result.error)
        nodes = list(result.data['layoutContract']['containerTree'])
        while nodes:
            line_node = nodes.pop()
            if line_node.get('type') == 'field' and line_node.get('name') == 'line_ids':
                break
            nodes.extend(line_node.get('children') or [])
        else:
            self.fail('installed income contract line field is absent from the generated contract')
        line_info = line_node['fieldInfo']
        line_source = line_info['relationContext']
        root = load_relation_view(income_model, line_source['view_id'])
        self.assertEqual(occurrence_context(root, 'line_ids', line_source['locator']),
                         "{'default_contract_id': contract_id}")
        self.assertEqual(line_info['context'], {'default_contract_id': False})
        self.assertEqual(line_info['relationDraftPolicy']['candidate_query'], {
            'parent_field_authority': 'saved_record', 'accepts_draft_values': False,
            'dependency_status': 'requires_saved_parent',
            'dependency_required_code': 'RELATION_DRAFT_CONTEXT_REQUIRED',
        })
        line_result = ApiDataHandler(self.env).run(payload={'params': {
            'op': 'list', 'model': income_model._fields['line_ids'].comodel_name,
            'relation_context': line_source, 'fields': ['id'],
        }})
        self.assertEqual(line_result['error']['code'], 422)
        self.assertEqual(line_result['error']['reason_code'], 'RELATION_DRAFT_CONTEXT_REQUIRED')

        payment_view = self.env.ref('smart_construction_core.view_payment_request_form')
        payment = self.env[payment_view.model]
        result = UiContractV2Handler(self.env, su_env=self.env['ir.model'].sudo().env).handle({
            'op': 'model', 'model': payment._name, 'view_id': payment_view.id,
            'view_type': 'form', 'render_profile': 'create',
            'client_type': 'web_pc', 'delivery_profile': 'full',
            'accepted_contract_versions': ['2.7.x'],
            'client_contract_capabilities': list(WEB_CLIENT_CONTRACT_CAPABILITIES),
        })
        self.assertTrue(result.ok, result.error)
        nodes = list(result.data['layoutContract']['containerTree'])
        while nodes:
            relation = nodes.pop()
            if relation.get('type') == 'field' and relation.get('name') == 'contract_id':
                break
            nodes.extend(relation.get('children') or [])
        else:
            self.fail('installed payment contract relation is absent from the generated contract')
        relation_info = relation['fieldInfo']
        source = relation_info['relationContext']
        from odoo.addons.smart_core.core.native_relation_context import relation_fields
        root = load_relation_view(payment, source['view_id'])
        self.assertEqual(occurrence_context(root, 'contract_id', source['locator']), '{}')
        native = next(occurrence for locator, occurrence in relation_fields(root) if locator == source['locator'])
        self.assertEqual(native.get('domain'), "[('project_id', '=', project_id)]")
        declared = ast.literal_eval(native.get('options'))['relation_entry']
        entry = relation_info.get('relation_entry') or relation_info['relationEntry']
        self.assertEqual(entry['display_field'], declared['display_field'])
        self.assertEqual(relation_info['relationDraftPolicy']['candidate_query']['dependency_status'],
                         'requires_draft_values')
        denied = ApiDataHandler(self.env).run(payload={'params': {
            'op': 'list', 'model': payment._fields['contract_id'].comodel_name, 'fields': ['id'],
            'relation_context': source,
        }})
        self.assertEqual(denied['error']['code'], 422)
        self.assertEqual(denied['error']['reason_code'], 'RELATION_DRAFT_CONTEXT_REQUIRED')
        self._assert_installed_progress_draft_candidates(project)

    def _assert_installed_progress_draft_candidates(self, project):
        from odoo.addons.smart_core.handlers.api_data import ApiDataHandler
        from odoo.addons.smart_core.core.native_relation_context import load_relation_view, relation_fields

        view = self.env.ref('smart_construction_core.view_project_progress_entry_form')
        model = self.env[view.model]
        self.assertTrue(model._fields['wbs_id'].required)
        result = UiContractV2Handler(self.env, su_env=self.env['ir.model'].sudo().env).handle({
            'op': 'model', 'model': model._name, 'view_id': view.id,
            'view_type': 'form', 'render_profile': 'create',
            'client_type': 'web_pc', 'delivery_profile': 'full',
            'accepted_contract_versions': ['2.7.x'],
            'client_contract_capabilities': list(WEB_CLIENT_CONTRACT_CAPABILITIES),
        })
        self.assertTrue(result.ok, result.error)
        nodes = list(result.data['layoutContract']['containerTree'])
        while nodes:
            node = nodes.pop()
            if node.get('type') == 'field' and node.get('name') == 'wbs_id':
                break
            nodes.extend(node.get('children') or [])
        else:
            self.fail('installed progress measurement WBS field is absent from the generated contract')
        info = node['fieldInfo']
        source = info['relationContext']
        root = load_relation_view(model, source['view_id'])
        native = next(occurrence for locator, occurrence in relation_fields(root) if locator == source['locator'])
        self.assertEqual(native.get('domain'), "[('project_id','=',project_id)]")
        self.assertEqual(info['relationDraftPolicy']['candidate_query'], {
            'parent_field_authority': 'saved_record', 'accepts_draft_values': True,
            'dependency_status': 'requires_draft_values', 'dependency_required_code': 'RELATION_DRAFT_CONTEXT_REQUIRED',
            'draft_input': {'carrier': 'domain', 'parent_field': 'project_id', 'target_field': 'project_id', 'operator': '='},
        })
        other_project = self.env[project._name].with_context(tracking_disable=True).create({
            'name': 'Outside draft project', 'company_id': project.company_id.id,
            'operation_strategy': 'direct', 'privacy_visibility': 'employees',
        })
        Wbs = self.env[model._fields['wbs_id'].comodel_name].with_context(tracking_disable=True)
        selected, outside = Wbs.create([
            {'name': 'Draft relation WBS', 'project_id': project.id},
            {'name': 'Outside draft relation WBS', 'project_id': other_project.id},
        ])
        query = {'op': 'list', 'model': Wbs._name, 'fields': ['id'], 'relation_context': source}
        handler = ApiDataHandler(self.env)
        found = handler.run(payload={'params': {
            **query, 'domain': ['|', ('project_id', '=', project.id), ('id', '=', outside.id)],
        }})
        self.assertIsInstance(found, tuple, found)
        self.assertEqual([row['id'] for row in found[0]['records']], [selected.id])
        denied = handler.run(payload={'params': {
            **query, 'current_project_id': project.id, 'domain': [('project_id', '=', other_project.id)],
        }})
        self.assertEqual(denied['error']['code'], 403)
        self.assertEqual(denied['error']['message'], 'RELATION_CONTEXT_DENIED')

    def test_existing_identity_declarations_sync_from_xml_facts(self):
        from ..services.product_default_roles import load_product_default_roles
        from ..services.product_menu_source import load_raw_source

        source = load_raw_source()
        contract = source["product_policy_profiles"]
        Policy = self.env["sc.product.policy"].sudo().with_context(active_test=False)
        records = Policy.search([
            ("product_key", "in", ("construction.standard", "construction.preview")),
        ])
        self.assertEqual(len(records), 2)
        stale_catalog = deepcopy(contract["role_catalog"])
        for role in stale_catalog["default_roles"]:
            role["business_capabilities"] = []
        records.write({"role_catalog": stale_catalog})
        records.flush_recordset(["role_catalog"])
        with self.assertRaisesRegex(
            ValueError,
            "PRODUCT_DEFAULT_ROLE_CAPABILITY_CLOSURE_MISMATCH",
        ):
            load_product_default_roles(self.env)

        self.assertTrue(Policy.sync_construction_menu_product_policies())
        records.invalidate_recordset(["role_catalog", "role_surface"])

        for record in records:
            self.assertEqual(record.role_catalog, contract["role_catalog"])
        loaded = load_product_default_roles(self.env)
        self.assertEqual(
            sorted(role["role_code"] for role in loaded["roles"]),
            sorted(role["role_code"] for role in contract["role_catalog"]["default_roles"]),
        )

    def test_declared_admin_surface_owns_the_entry_route(self):
        leaf = {
            "menu_id": 431,
            "action_id": 808,
            "route": "/admin/business-config",
            "entry_target": {
                "type": "admin_surface",
                "surface": "business_config",
                "route": "/admin/business-config",
            },
        }
        _apply_scene_target_projection(
            leaf,
            {(431, 808): "entry.smart_construction_core.menu_sc_business_config_workbench"},
        )
        self.assertEqual(leaf["route"], "/admin/business-config")
        self.assertEqual(leaf["entry_target"]["type"], "admin_surface")
        self.assertEqual(leaf["entry_target"]["surface"], "business_config")

    def test_fresh_install_declares_configuration_entries(self):
        # A fresh Odoo admin has no industry configuration roles. Native menu
        # search applies menu groups even in sudo mode; declare the principal
        # prerequisite without changing any menu, exemption or publication fact.
        menus = self.env['ir.ui.menu'].browse([
            self.env.ref(xmlid).id for xmlid in DIRECT_CONFIGURATION_MENU_XMLIDS
        ])
        self.env.user.write({'groups_id': [(4, group.id) for group in menus.mapped('groups_id')]})
        index, by_id, _ = runtime_menu_scope(
            self.env,
            load_maintained_runtime_surface(self.env),
        )
        from ..services.scenario_product_declarations import _load_surface
        expected_scenarios = {
            binding['menu_key']: row['key']
            for row in _load_surface()['scenarios']
            for binding in row.get('bindings', [])
            if binding['menu_key'] in DIRECT_CONFIGURATION_MENU_XMLIDS
        }
        self.assertTrue(expected_scenarios)
        self.assertEqual(set(DIRECT_CONFIGURATION_MENU_XMLIDS), set(expected_scenarios))
        for xmlid in DIRECT_CONFIGURATION_MENU_XMLIDS:
            with self.subTest(xmlid=xmlid):
                menu = self.env.ref(xmlid)
                self.assertTrue(menu.sc_scenario_exempt)
                self.assertIn(menu.id, by_id, (xmlid, menu.active, menu.get_external_id()))
                self.assertEqual(index[by_id[menu.id]]['location'], 'scenario')
                self.assertTrue(index[by_id[menu.id]]['direct_platform_exempt'])
                entry = self.env['sc.product.scenario.entry'].sudo().search([
                    ('menu_id', '=', menu.id),
                ], limit=1)
                self.assertTrue(entry)
                self.assertEqual(entry.scenario_id.code, expected_scenarios[xmlid])

    def test_upgrade_preserves_direct_declarations_and_revoked_generic_entries(self):
        Scenario = self.env['sc.product.scenario']
        Entry = self.env['sc.product.scenario.entry']
        params = self.env['ir.config_parameter'].sudo()
        module = self.env['ir.module.module'].search([('name', '=', 'smart_construction_core')])
        module.state = 'to upgrade'
        custom = Scenario.create({'code': 'test.custom.direct', 'name': 'Custom'})
        for xmlid in DIRECT_CONFIGURATION_MENU_XMLIDS:
            menu = self.env.ref(xmlid)
            Entry.create({'scenario_id': custom.id, 'menu_id': menu.id}).unlink()
            self.assertTrue(menu.sc_scenario_exempt)
        unknown = self.env['ir.ui.menu'].create({'name': 'Unknown leaf'})
        params.set_param('smart_construction_core.scenario_entry_scope.v1', False)
        Scenario.initialize_direct_entry_exemptions()
        for xmlid in DIRECT_CONFIGURATION_MENU_XMLIDS:
            self.assertTrue(self.env.ref(xmlid).sc_scenario_exempt)
        self.assertFalse(unknown.sc_scenario_exempt)
        Scenario.initialize_direct_entry_exemptions()
        self.assertTrue(self.env.ref(DIRECT_CONFIGURATION_MENU_XMLIDS[0]).sc_scenario_exempt)

    def test_fresh_install_declares_shell_and_platform_direct_entries(self):
        index, by_id, _ = runtime_menu_scope(
            self.env,
            load_maintained_runtime_surface(self.env),
        )
        Entry = self.env["sc.product.scenario.entry"].sudo()
        for xmlid in DIRECT_WORKSPACE_MENU_XMLIDS + DIRECT_PLATFORM_MENU_XMLIDS:
            with self.subTest(xmlid=xmlid):
                menu = self.env.ref(xmlid)
                if xmlid != "smart_construction_core.menu_sc_workspace_home":
                    self.assertTrue(menu.action)
                self.assertTrue(menu.sc_scenario_exempt)
                location = index[by_id[menu.id]]
                self.assertTrue(location.get("direct_platform_exempt"))
                self.assertTrue(location_business_enabled(location, {}))
                bound = bool(Entry.search_count([("menu_id", "=", menu.id)]))
                self.assertEqual(
                    location["location"],
                    "scenario" if bound else "exempt",
                )

    def test_navigation_exemption_is_one_time_and_direct_binding_survives(self):
        Scenario = self.env["sc.product.scenario"]
        Param = self.env["ir.config_parameter"].sudo()
        menu = self.env.ref(DIRECT_WORKSPACE_MENU_XMLIDS[0])
        Param.set_param(NAVIGATION_ENTRY_SCOPE_MARKER, False)
        Scenario.initialize_navigation_entry_exemptions()
        self.assertTrue(menu.sc_scenario_exempt)
        menu.sc_scenario_exempt = False
        Scenario.initialize_navigation_entry_exemptions()
        self.assertFalse(menu.sc_scenario_exempt)
        self.assertTrue(Param.get_param(NAVIGATION_ENTRY_SCOPE_MARKER))

    def test_direct_platform_exemption_survives_disabled_scenario_filter(self):
        Scenario = self.env["sc.product.scenario"]
        Param = self.env["ir.config_parameter"].sudo()
        menu = self.env.ref("smart_construction_core.menu_sc_runtime_user_management")
        entry = self.env["sc.product.scenario.entry"].sudo().search([
            ("menu_id", "=", menu.id),
        ], limit=1)
        self.assertTrue(entry)
        self.assertTrue(menu.sc_scenario_exempt)
        Scenario.initialize_navigation_entry_exemptions()
        self.assertTrue(menu.sc_scenario_exempt)
        index, menu_ids, _ = runtime_menu_scope(
            self.env,
            load_maintained_runtime_surface(self.env),
        )
        location = index[menu_ids[menu.id]]
        self.assertEqual(location["location"], "scenario")
        self.assertEqual(entry.scenario_id.code, "admin.organization")
        authority = {
            "primary_actions": [{
                "menu_id": menu.id,
                "action_id": menu.action.id,
                "menu_xmlid": menu.get_external_id()[menu.id],
            }],
        }
        filtered = filter_business_authority(
            authority,
            surface_index=index,
            enabled=business_states({business_key(entry.scenario_id.code): False}),
            entries=[],
            menu_xmlids_by_id=menu_ids,
            menu_xmlids_by_action={menu.action.id: [menu.get_external_id()[menu.id]]},
            company_id=self.env.company.id,
        )
        self.assertEqual(filtered["primary_actions"], authority["primary_actions"])
        self.assertTrue(
            filtered["scenario_composition"]["selected_by_menu"][str(menu.id)][
                "direct_exempt"
            ]
        )

    def test_unbound_configuration_entry_survives_disabled_center_projection(self):
        menu = self.env.ref(
            "smart_construction_core.menu_sc_enterprise_initialization"
        )
        menu_xmlid = menu.get_external_id()[menu.id]
        self.assertTrue(menu.sc_scenario_exempt)
        self.env["sc.product.scenario.entry"].sudo().search([
            ("menu_id", "=", menu.id),
        ]).unlink()
        index, menu_ids, _ = runtime_menu_scope(
            self.env,
            load_maintained_runtime_surface(self.env),
        )
        location = index[menu_ids[menu.id]]
        self.assertEqual(location["location"], "exempt")
        self.assertTrue(location["direct_platform_exempt"])
        self.assertEqual(location["direct_platform_kind"], "configuration")

        authority = {
            "admin_actions": [{
                "menu_id": menu.id,
                "action_id": menu.action.id,
                "menu_xmlid": menu_xmlid,
                "label": menu.name,
                "route": f"/a/{menu.action.id}?menu_id={menu.id}",
                "delivery_bucket": "delivery_business_config",
                "entry_target": {
                    "type": "compatibility",
                    "delivery_scope": "configuration",
                },
            }],
        }
        filtered = filter_business_authority(
            authority,
            surface_index=index,
            enabled={},
            entries=[],
            menu_xmlids_by_id=menu_ids,
            menu_xmlids_by_action={menu.action.id: [menu_xmlid]},
            company_id=self.env.company.id,
        )
        self.assertEqual(filtered["admin_actions"], authority["admin_actions"])
        composition = filtered["scenario_composition"]
        self.assertFalse(
            composition["center_enablement"][
                "construction.center.product_configuration"
            ]
        )
        selected = composition["selected_by_menu"][str(menu.id)]
        self.assertEqual(selected["location"], "exempt")
        self.assertTrue(selected["direct_exempt"])
        self.assertEqual(selected["direct_platform_kind"], "configuration")

        nav = [{
            "key": f"menu:{menu.id}",
            "label": menu.name,
            "menu_id": menu.id,
            "action_id": menu.action.id,
            "menu_xmlid": menu_xmlid,
            "route": f"/a/{menu.action.id}?menu_id={menu.id}",
            "children": [],
            "delivery_bucket": "delivery_business_config",
            "entry_target": {
                "type": "compatibility",
                "delivery_scope": "configuration",
            },
            "policy_center_key": "construction.center.product_configuration",
            "policy_center_label": "产品配置",
            "policy_center_sequence": 110,
        }]
        projected = project_authorized_nav_with_env(
            self.env,
            nav,
            filtered,
        )

        def menu_ids_in_tree(nodes):
            found = set()
            for node in nodes or []:
                if not isinstance(node, dict):
                    continue
                canonical = (
                    node.get("canonical_navigation")
                    if isinstance(node.get("canonical_navigation"), dict)
                    else {}
                )
                found.add(int(node.get("menu_id") or canonical.get("menu_id") or 0))
                found.update(menu_ids_in_tree(node.get("children") or []))
            return found

        self.assertIn(menu.id, menu_ids_in_tree(projected["nav"]))

    def test_disabled_business_direct_pages_do_not_materialize_centers(self):
        Entry = self.env["sc.product.scenario.entry"].sudo()
        menu_xmlids = (
            "smart_construction_core.menu_sc_my_work",
            "smart_construction_core.menu_sc_runtime_user_management",
            "smart_construction_core.menu_sc_business_config_workbench",
        )
        menus = {
            xmlid: self.env.ref(xmlid)
            for xmlid in menu_xmlids
        }
        enabled = {
            entry.scenario_id.code: False
            for entry in Entry.search([("menu_id", "in", [menu.id for menu in menus.values()])])
        }
        authority = {"primary_actions": [
            {
                "menu_id": menu.id,
                "action_id": menu.action.id,
                "menu_xmlid": xmlid,
            }
            for xmlid, menu in menus.items()
        ]}
        index, menu_ids, _ = runtime_menu_scope(
            self.env,
            load_maintained_runtime_surface(self.env),
        )
        filtered = filter_business_authority(
            authority,
            surface_index=index,
            enabled=enabled,
            entries=[],
            menu_xmlids_by_id=menu_ids,
            menu_xmlids_by_action={
                menu.action.id: [xmlid]
                for xmlid, menu in menus.items()
            },
            company_id=self.env.company.id,
        )
        self.assertEqual(filtered["primary_actions"], authority["primary_actions"])

        workspace_home = self.env.ref(
            "smart_construction_core.menu_sc_workspace_home"
        )
        role_home_nav = [{
            "label": "业务场景",
            "children": [{
                "label": "工作台",
                "policy_center_key": "workspace.home.workbench",
                "policy_center_label": "工作台",
                "policy_center_sequence": 10,
                "children": [{
                    "label": "角色首页",
                    "menu_id": workspace_home.id,
                    "action_id": 0,
                    "menu_xmlid": "smart_construction_core.menu_sc_workspace_home",
                    "scene_key": "workspace.home",
                    "route": "/s/workspace.home",
                    "entry_target": {
                        "type": "scene",
                        "scene_key": "workspace.home",
                        "compatibility_refs": {"menu_id": workspace_home.id},
                    },
                    "policy_center_key": "workspace.home.workbench",
                    "policy_center_label": "工作台",
                    "policy_center_sequence": 10,
                }],
            }],
        }]
        projected = project_authorized_nav_with_env(
            self.env,
            role_home_nav,
            filtered,
        )
        center_keys = {
            center["key"]
            for center in projected["tree"]["centers"]
        }
        self.assertNotIn("workspace.home.workbench", center_keys)
        self.assertNotIn("construction.center.administration", center_keys)
        self.assertIn("construction.center.product_configuration", center_keys)
        self.assertEqual([node["label"] for node in projected["nav"]], ["业务场景", "产品配置"])

        workbench_entry = Entry.search([
            ("menu_id", "=", menus[
                "smart_construction_core.menu_sc_my_work"
            ].id),
        ], limit=1)
        admin_entry = Entry.search([
            ("menu_id", "=", menus[
                "smart_construction_core.menu_sc_runtime_user_management"
            ].id),
        ], limit=1)
        filtered = filter_business_authority(
            authority,
            surface_index=index,
            enabled={
                **enabled,
                workbench_entry.scenario_id.code: True,
                admin_entry.scenario_id.code: True,
            },
            entries=[],
            menu_xmlids_by_id=menu_ids,
            menu_xmlids_by_action={
                menu.action.id: [xmlid]
                for xmlid, menu in menus.items()
            },
            company_id=self.env.company.id,
        )
        projected = project_authorized_nav_with_env(
            self.env,
            [],
            filtered,
        )
        center_keys = {
            center["key"]
            for center in projected["tree"]["centers"]
        }
        self.assertIn("workspace.home.workbench", center_keys)
        self.assertIn("construction.center.administration", center_keys)
        self.assertEqual([node["label"] for node in projected["nav"]], ["业务场景", "产品配置"])
        self.assertIn("construction.center.product_configuration", center_keys)
        self.assertNotIn("产品配置", [node["label"] for node in projected["nav"][0]["children"]])

    def test_bound_business_page_still_cannot_claim_direct_exemption(self):
        menu = self.env.ref("smart_construction_core.menu_sc_user_payment_apply")
        self.assertTrue(self.env["sc.product.scenario.entry"].sudo().search_count([
            ("menu_id", "=", menu.id),
        ]))
        menu.sc_scenario_exempt = False
        with self.assertRaises(ValidationError):
            menu.sc_scenario_exempt = True

    def test_direct_exemption_does_not_expand_native_menu_visibility(self):
        config_group = self.env.ref(
            "smart_construction_core.group_sc_cap_business_config_admin"
        )
        menu = self.env.ref("smart_construction_core.menu_sc_runtime_user_management")
        self.assertTrue(menu.sc_scenario_exempt)
        self.assertIn(config_group, menu.groups_id)
        principal = self.env["res.users"].with_context(no_reset_password=True).create({
            "name": "Direct exemption ACL principal",
            "login": "direct.exemption.acl.principal",
            "groups_id": [(6, 0, [self.env.ref("base.group_user").id])],
        })
        self.assertNotIn(
            menu.id,
            self.env["ir.ui.menu"].with_user(principal)._visible_menu_ids(),
        )

    def test_completed_install_does_not_restore_revoked_declaration(self):
        menu = self.env.ref(DIRECT_CONFIGURATION_MENU_XMLIDS[0])
        menu.sc_scenario_exempt = False
        self.env['sc.product.scenario'].initialize_direct_entry_exemptions()
        self.assertFalse(menu.sc_scenario_exempt)
        unknown = self.env['ir.ui.menu'].create({'name': 'Unknown action', 'action': '%s,%s' % (menu.action._name, menu.action.id)})
        self.assertFalse(unknown.sc_scenario_exempt)

    def test_scope_indexes_group_gated_menus_for_unprivileged_principal(self):
        """The scene-fact index must not inherit native menu visibility."""
        from odoo.addons.smart_construction_core.services.scenario_surface_projection import runtime_menu_scope

        config_group = self.env.ref(
            'smart_construction_core.group_sc_cap_business_config_admin'
        )
        principal = self.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'Scope index principal',
            'login': 'scope.index.principal',
            'groups_id': [(6, 0, [self.env.ref('base.group_user').id])],
        })
        menu = self.env['ir.ui.menu'].create({
            'name': 'Group-gated config leaf',
            'parent_id': self.env.ref('smart_construction_core.menu_sc_root').id,
            'sc_scenario_exempt': True,
            'groups_id': [(4, config_group.id)],
        })
        # Native visible search still hides it from the unprivileged principal.
        principal_env = self.env(user=principal.id)
        self.assertFalse(principal_env['ir.ui.menu'].sudo().search([('id', '=', menu.id)]))
        # The fact index must still resolve the menu and its explicit exemption.
        index, by_id, _ = runtime_menu_scope(principal_env)
        self.assertIn(menu.id, by_id)
        self.assertEqual(index[by_id[menu.id]]['location'], 'exempt')

    def test_maintained_surface_falls_back_to_native_center_when_policy_is_incomplete(self):
        scenario = self.env["sc.product.scenario"].sudo().create({
            "code": "test.native.center.fallback",
            "name": "Native center fallback",
        })
        menu = self.env.ref("smart_construction_core.menu_sc_construction_contract")
        self.env["sc.product.scenario.entry"].sudo().create({
            "scenario_id": scenario.id,
            "menu_id": menu.id,
            "intent": "view",
        })
        surface = load_maintained_runtime_surface(self.env)
        row = next(
            row
            for row in surface["scenarios"]
            if row["key"] == scenario.code
        )
        self.assertEqual(len(row["bindings"]), 1)
        self.assertEqual(
            row["bindings"][0]["center_key"],
            "construction.center.contract",
        )
        self.assertTrue(row["bindings"][0]["center_name"])

    def test_xmlid_batches_match_native_choice_and_keep_group_authority_live(self):
        from unittest.mock import patch
        from odoo.addons.smart_core.delivery.menu_service import MenuService
        from ..services import scenario_surface_projection as projection

        groups = self.env['res.groups'].create([
            {'name': 'Batch metadata with aliases'}, {'name': 'Batch metadata without XMLID'},
        ])
        metadata = self.env['ir.model.data']
        for name in ['first_group_alias', 'second_group_alias']:
            metadata.create({'module': 'test_r7_metadata', 'name': name,
                             'model': 'res.groups', 'res_id': groups[0].id})
        expected = {group.id: group.get_external_id().get(group.id, '') for group in groups}
        principal = self.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'Metadata batch principal', 'login': 'test.r7.metadata.principal',
            'groups_id': [(6, 0, [self.env.ref('base.group_user').id])],
        })
        service = MenuService(self.env(user=principal.id))
        original = type(groups).get_external_id
        calls = []
        def observe(records):
            calls.append(records.ids)
            return original(records)
        with patch.object(type(groups), 'get_external_id', observe):
            self.assertFalse(service._groups_authorize_current_user(groups))
            principal.write({'groups_id': [(4, groups[0].id)]})
            self.assertTrue(service._groups_authorize_current_user(groups))
            principal.write({'groups_id': [(3, groups[0].id)]})
            self.assertFalse(service._groups_authorize_current_user(groups))
        self.assertEqual(calls, [groups.ids])
        self.assertEqual(service._group_xmlid_cache, expected)

        menu = self.env['ir.ui.menu'].create({
            'name': 'Archived metadata binding', 'active': False,
            'groups_id': [(4, groups[0].id)],
        })
        for name in ['first_menu_alias', 'second_menu_alias']:
            metadata.create({'module': 'test_r7_metadata', 'name': name,
                             'model': 'ir.ui.menu', 'res_id': menu.id})
        scenario = self.env['sc.product.scenario'].create({
            'code': 'test.r7.metadata', 'name': 'Archived metadata scenario', 'active': False,
        })
        self.env['sc.product.scenario.entry'].create({'scenario_id': scenario.id, 'menu_id': menu.id})
        actor_env = self.env(user=principal.id)
        with patch.object(projection, '_menu_external_ids', return_value={}):
            before = projection.load_maintained_runtime_surface(actor_env)
            before_scope = projection.runtime_menu_scope(actor_env, before)
        after = projection.load_maintained_runtime_surface(actor_env)
        self.assertEqual(after, before)
        self.assertEqual(projection.runtime_menu_scope(actor_env, after), before_scope)
        archived = next(row for row in after['scenarios'] if row['key'] == scenario.code)
        self.assertFalse(archived['active'])
        self.assertEqual(archived['bindings'][0]['menu_key'], menu.get_external_id()[menu.id])

    def _migration(self, version_dir):
        path = Path(__file__).resolve().parents[1] / (
            "migrations/%s/pre-migrate.py" % version_dir
        )
        return runpy.run_path(str(path))["migrate"]

    @staticmethod
    def _cursor(table_exists, xmlid_row=None):
        class Cursor:
            def __init__(self):
                self.queries = []
                self.row = None

            def execute(self, query, params=None):
                normalized = " ".join(str(query).split())
                self.queries.append((normalized, params))
                if normalized.startswith("SELECT to_regclass"):
                    self.row = (
                        ("public.sc_product_scenario_entry",)
                        if table_exists else (None,)
                    )
                elif normalized.startswith("SELECT res_id"):
                    self.row = xmlid_row
                else:
                    self.row = None

            def fetchone(self):
                return self.row

        return Cursor()

    def test_old_version_without_scenario_table_is_a_compatible_noop(self):
        for version_dir in ("17.0.0.180", "17.0.0.181"):
            for installed_version in ("17.0.0.172", "17.0.0.173"):
                with self.subTest(version_dir=version_dir, version=installed_version):
                    cursor = self._cursor(False)
                    self._migration(version_dir)(cursor, installed_version)
                    self.assertEqual(1, len(cursor.queries))
                    self.assertIn("to_regclass", cursor.queries[0][0])

    def test_modern_version_without_scenario_table_must_fail(self):
        for version_dir in ("17.0.0.180", "17.0.0.181"):
            for installed_version in (
                "17.0.0.174",
                "17.0.0.179",
                "17.0.0.180",
                "17.0.0.182",
            ):
                with self.subTest(version_dir=version_dir, version=installed_version):
                    cursor = self._cursor(False)
                    with self.assertRaisesRegex(
                        RuntimeError, "SCENARIO_ENTRY_TABLE_MISSING_INVALID_STATE"
                    ):
                        self._migration(version_dir)(cursor, installed_version)
                    self.assertEqual(1, len(cursor.queries))

    def test_unknown_version_without_scenario_table_must_fail(self):
        for version_dir in ("17.0.0.180", "17.0.0.181"):
            for installed_version in ("", None, "garbage", "17.0"):
                with self.subTest(version_dir=version_dir, version=installed_version):
                    cursor = self._cursor(False)
                    with self.assertRaisesRegex(
                        RuntimeError, "SCENARIO_ENTRY_TABLE_MISSING_UNKNOWN_VERSION"
                    ):
                        self._migration(version_dir)(cursor, installed_version)
                    self.assertEqual(1, len(cursor.queries))

    def test_existing_table_runs_original_migration_operations(self):
        cursor = self._cursor(True)
        self._migration("17.0.0.180")(cursor, "17.0.0.174")
        self.assertEqual(2, len(cursor.queries))
        self.assertIn("ALTER TABLE sc_product_scenario_entry", cursor.queries[-1][0])
        self.assertIn(
            "DROP CONSTRAINT IF EXISTS sc_product_scenario_entry_menu_uniq",
            cursor.queries[-1][0],
        )

        cursor = self._cursor(True, xmlid_row=(321,))
        self._migration("17.0.0.181")(cursor, "17.0.0.174")
        self.assertEqual(3, len(cursor.queries))
        self.assertIn("SELECT res_id", cursor.queries[1][0])
        self.assertIn("DELETE FROM sc_product_scenario_entry", cursor.queries[2][0])
        self.assertEqual((321,), cursor.queries[2][1])

    def test_existing_table_without_runtime_user_xmlid_keeps_entries(self):
        cursor = self._cursor(True, xmlid_row=None)
        self._migration("17.0.0.181")(cursor, "17.0.0.174")
        self.assertEqual(2, len(cursor.queries))
        self.assertFalse(any("DELETE FROM" in query for query, _params in cursor.queries))

    def test_runtime_user_management_keeps_scenario_identity_and_direct_access(self):
        menu = self.env.ref(
            "smart_construction_core.menu_sc_runtime_user_management",
            raise_if_not_found=False,
        )
        self.assertTrue(menu)
        entry = self.env["sc.product.scenario.entry"].sudo().search([
            ("menu_id", "=", menu.id),
        ], limit=1)
        self.assertTrue(entry)
        self.assertEqual(entry.scenario_id.code, "admin.organization")
        self.assertTrue(menu.sc_scenario_exempt)
