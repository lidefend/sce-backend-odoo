"""Enterprise-role administration uses native CRUD/import and company rules."""
import json
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from lxml import etree
from odoo import models as odoo_models
from ..services import capability_registry
from ..services.business_role_capabilities import AUTHORIZATIONS
from ..services.product_default_roles import (
    SOURCE_KIND as PRODUCT_DEFAULT_SOURCE,
    _group_authority,
    load_product_default_roles,
    product_default_role,
)

from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.addons.smart_core.core import unified_page_contract_v2_assembler
from odoo.addons.smart_core.core.native_onchange_spec import (
    build_native_onchange_spec,
    onchange_native_child,
)
from odoo.addons.smart_core.handlers.api_data import ApiDataHandler
from odoo.tests.common import tagged
from .business_case import BusinessTransactionCase


@tagged('post_install', '-at_install', 'business_role')
class TestBusinessRole(BusinessTransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env.user.company_id = cls.env.company
        cls.company = cls.env.company
        cls.other = cls.env['res.company'].create({'name': 'AUTH02 other enterprise'})
        cls.register_business_company(cls.other)
        cls.admin = cls.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'Business role administrator', 'login': 'business_role_admin',
            'company_id': cls.company.id, 'company_ids': [(6, 0, cls.company.ids)],
            'groups_id': [(6, 0, [cls.env.ref('base.group_user').id,
                                 cls.env.ref('smart_construction_core.group_sc_cap_business_config_admin').id])],
        })
        cls.Roles = cls.env['sc.business.role'].with_user(cls.admin).with_context(allowed_company_ids=cls.company.ids)

    def _role(self, **extra):
        return self.Roles.create(dict(name='Project observer', code='observer', company_id=self.company.id, **extra))

    def _entry_scene_key(self, menu):
        return "entry.%s" % menu.get_external_id()[menu.id]

    def _route_role(self, operation, **params):
        """Use the real permission, registry, router and handler chain.

        Only the already-authenticated HTTP request carrier is supplied by the
        test; no authorization, dispatch or ORM implementation is mocked.
        """
        from odoo.addons.smart_core.core import intent_router
        from odoo.addons.smart_core.core.context import RequestContext
        from odoo.addons.smart_core.security import intent_permission, intent_authorization
        env = self.Roles.env
        request = SimpleNamespace(env=env, uid=env.uid)
        intent = 'api.data.unlink' if operation == 'unlink' else 'api.data'
        payload = {'intent': intent, 'params': {
            'model': 'sc.business.role', 'op': operation, **params,
        }, 'context': dict(env.context)}
        ctx = RequestContext(env, env.user, payload, request)
        with patch.object(intent_permission, 'request', request), \
                patch.object(intent_router, 'request', request), \
                patch.object(intent_authorization, 'handler_group_decision',
                             wraps=intent_authorization.handler_group_decision) as decisions:
            intent_permission.check_intent_permission(ctx)
            result = intent_router.route_intent_payload(payload, ctx)
            decisions.assert_called_once()
            return result

    def test_business_role_form_saves_instead_of_claiming_a_draft_lifecycle(self):
        source = {
            "model": "sc.business.role",
            "view_type": "form",
            "head": {"model": "sc.business.role", "render_profile": "create"},
            "permissions": {"read": True, "create": True, "write": False},
            "fields": {"name": {"name": "name", "type": "char"}},
            "views": {
                "form": {
                    "layout": [{
                        "type": "sheet",
                        "children": [{"type": "field", "name": "name"}],
                    }],
                },
            },
        }
        contract = unified_page_contract_v2_assembler.assemble_unified_page_contract_v2(
            source,
            source_type="ui.contract",
            client_type="web_pc",
            request_id="test.business-role.persisted-save",
        )
        save = next(
            row for row in contract["actionContract"]["actionRuleList"]
            if row["actionId"] == "form.save"
        )
        self.assertEqual(save["label"], "保存")
        self.assertEqual(save["actionSemantics"]["purpose"], "save")
        self.assertEqual(save["actionSemantics"]["executor"], "record.save")
        self.assertFalse(any(
            (row.get("actionSemantics") or {}).get("purpose") == "submit"
            for row in contract["actionContract"]["actionRuleList"]
        ))

    def test_role_form_guidance_uses_existing_authorization_facts(self):
        view = self.env.ref('smart_construction_core.view_business_role_form')
        arch = etree.fromstring(self.Roles.get_view(view.id, 'form')['arch'])
        hints = {
            node.get('invisible'): ' '.join(' '.join(node.itertext()).split())
            for node in arch.xpath('.//div[@name="role_create_guidance" or @name="role_saved_guidance"]')
        }
        self.assertIn('授权人员可以留空', hints['id'])
        self.assertIn('按企业审批规则办理', hints['id'])
        self.assertIn('查看授权进度', hints['not id'])
        self.assertIn('在「授权人员」查看每人的授权结果', hints['not id'])
        self.assertIn('如有待审批或办理失败的授权，可通过「查看授权进度」查看详情', hints['not id'])
        self.assertIn('分配人员', hints['not id'])
        for external_id in ('action_business_role', 'action_business_role_assignment_wizard'):
            action = self.env.ref(f'smart_construction_core.{external_id}')
            self.assertEqual(action.context, "{'uid': uid}")
        [edit] = arch.xpath('.//button[@name="action_new_version"]')
        self.assertIn('not id', edit.get('invisible'))

    def test_role_configuration_action_stays_on_role_route(self):
        role = self._role()
        action = role.with_user(self.admin).action_new_version()
        declared_action = self.env.ref(
            'smart_construction_core.action_business_role'
        )
        declared_menu = self.env.ref(
            'smart_construction_core.menu_business_role'
        )
        version = role.draft_version_id
        self.assertEqual(action['id'], declared_action.id)
        self.assertEqual(action['menu_id'], declared_menu.id)
        self.assertEqual(action['name'], 'Project observer：配置业务职责')
        self.assertEqual(action['res_model'], role._name)
        self.assertEqual(action['res_id'], role.id)
        self.assertEqual(action['view_mode'], 'form')
        self.assertEqual(
            action['views'][0][0],
            self.env.ref(
                'smart_construction_core.view_business_role_form'
            ).id,
        )
        self.assertEqual(version.role_id, role)
        self.assertEqual(declared_menu.action, declared_action)

        from odoo.addons.smart_core.core.navigation_entry_target import (
            normalize_odoo_action_result,
        )
        normalized = normalize_odoo_action_result(
            self.env,
            action,
            source_model=role._name,
            source_record_id=role.id,
        )
        refs = normalized["entry_target"]["compatibility_refs"]
        self.assertEqual(refs["action_id"], declared_action.id)
        self.assertEqual(refs["menu_id"], declared_menu.id)
        self.assertEqual(refs["model"], role._name)
        self.assertEqual(refs["view_modes"], ["form"])
        self.assertEqual(
            normalized["entry_target"]["record_entry"]["record_id"],
            role.id,
        )

    def test_role_configuration_can_discard_an_unsaved_adjustment(self):
        role = self._role()
        version = self._version(role)
        version.action_publish()
        current_version = role.current_version_id
        role.with_user(self.admin).action_new_version()
        draft = role.draft_version_id
        self.assertTrue(draft)
        self.assertEqual(role.configuration_state, 'pending')

        role.with_user(self.admin).action_discard_draft()

        self.assertFalse(role.draft_version_id)
        self.assertFalse(draft.exists())
        self.assertEqual(role.current_version_id, current_version)
        self.assertEqual(role.configuration_state, 'effective')

    def test_role_parent_write_routes_only_controlled_draft_fields(self):
        role = self._role()
        version = self._version(role)
        version.action_publish()
        with self.assertRaises(UserError):
            role.with_user(self.admin).write({
                'draft_operation_strategy_scope': 'direct',
            })
        role.with_user(self.admin).action_new_version()
        draft = role.draft_version_id
        line = draft.capability_group_line_ids
        self.assertEqual(len(line), 1)

        role.with_user(self.admin).write({
            'draft_capability_group_line_ids': [
                (
                    1,
                    line.id,
                    {
                        'group_xmlid': (
                            'smart_construction_core.group_sc_cap_project_user'
                        ),
                    },
                ),
            ],
            'draft_company_scope_mode': 'authorized_companies',
            'draft_operation_strategy_scope': 'direct',
        })

        draft.invalidate_recordset()
        self.assertEqual(
            draft.capability_group_line_ids.mapped('group_xmlid'),
            ['smart_construction_core.group_sc_cap_project_user'],
        )
        self.assertEqual(draft.company_scope_mode, 'authorized_companies')
        self.assertEqual(draft.operation_strategy_scope, 'direct')
        with self.assertRaises(AccessError):
            role.with_user(self.admin).write({
                'current_version_id': draft.id,
            })

    def test_role_user_update_recovers_exact_recorded_sources(self):
        with self._qualified_mapping():
            role = self._role()
            version = self._version(role)
            version.action_publish()
            user = self._subject('exact_source_recovery_subject')
            assignment = self._assignment(role, user)
            assignment.action_activate()
            user._sc_store_group_authority(
                None, 'GROUP_AUTHORITY_GROUP_DELETED'
            )
            self.assertEqual(
                user.sc_group_authority_state['status'],
                'unresolved',
            )
            next_version = self._version(role)
            next_version.action_publish()

            action = role.with_user(self.admin).action_update_assigned_users()
            batch = self.env[action['res_model']].with_user(self.admin).browse(action['res_id'])
            self.assertEqual(batch.state, 'draft')
            self.assertEqual(assignment.version_id, version)
            batch.action_preview()
            batch.action_execute()

            assignment.invalidate_recordset()
            user.invalidate_recordset(['sc_group_authority_state'])
            self.assertEqual(assignment.version_id, next_version)
            self.assertEqual(
                user.sc_group_authority_state['status'],
                'tracked',
            )

    def test_role_draft_capability_child_onchange_uses_native_group(self):
        role = self._role()
        version = self._version(role)
        version.action_publish()
        role.with_user(self.admin).action_new_version()
        draft = role.draft_version_id
        role_view = self.env.ref(
            'smart_construction_core.view_business_role_form'
        )
        spec = build_native_onchange_spec(
            role.with_user(self.admin),
            view_id=role_view.id,
        )
        self.assertIn('draft_capability_group_line_ids', spec)
        _, result = onchange_native_child(
            role.with_user(self.admin),
            {
                'id': role.id,
                'draft_version_id': draft.id,
                'draft_capability_group_line_ids': [],
            },
            spec,
            {
                'field': 'draft_capability_group_line_ids',
                'fields': ['group_xmlid'],
                'values': {
                    'group_xmlid': (
                        'smart_construction_core.group_sc_cap_quality_user'
                    ),
                },
                'changed_fields': ['group_xmlid'],
                'record_id': 0,
            },
            parent_id=role.id,
        )
        self.assertNotIn('business_surface', result['value'])

    def test_atomic_capability_maturity_is_derived_from_database_facts(self):
        capability_keys = (
            "sc_cap_business_role_manage",
            "sc_cap_business_role_version_manage",
            "sc_cap_business_role_assignment_manage",
            "sc_cap_business_role_audit_read",
        )
        results = {
            key: self.env.ref(
                "smart_construction_core.%s" % key
            ).with_user(self.admin)._atomic_capability_maturity()
            for key in capability_keys
        }
        self.assertTrue(all(row["mature"] for row in results.values()), results)
        self.assertEqual(
            {row["reason_code"] for row in results.values()},
            {"ATOMIC_CAPABILITY_MATURE"},
        )
        unsupported_family = self.env[
            "sc.capability"
        ].with_user(self.admin).new({
            "key": "business.role.report.test",
            "maturity_family": "report_action",
        })
        unsupported = unsupported_family._atomic_capability_maturity()
        self.assertFalse(unsupported["mature"])
        self.assertEqual(
            unsupported["reason_code"],
            "ATOMIC_CAPABILITY_VALIDATOR_NOT_IMPLEMENTED",
        )

    def test_scene_maturity_validates_the_effective_tile_payload(self):
        menu = self.env.ref("smart_construction_core.menu_business_role")
        action = menu.action
        other_action = self.env.ref(
            "smart_construction_core.menu_sc_workspace_my_project"
        ).action
        self.assertEqual(menu.action, action)
        self.assertNotEqual(action.id, other_action.id)
        capability = self.env.ref(
            "smart_construction_core.sc_cap_business_role_manage"
        ).with_user(self.admin)
        default_maturity = capability._atomic_capability_maturity()
        self.assertTrue(default_maturity["mature"], default_maturity)
        scene = self.env["sc.scene"].create({
            "code": "test.scene.effective.maturity",
            "name": "Effective tile maturity",
            "is_test": True,
            "tile_ids": [(0, 0, {
                "capability_id": capability.id,
                "payload_override": {"action_id": other_action.id},
            })],
        })
        status, issues, _validation = scene._validate_scene()
        self.assertEqual(status, "fail", issues)
        self.assertIn(
            "ATOMIC_CAPABILITY_IMMATURE",
            {issue.get("code") for issue in issues},
        )

    def test_atomic_capability_contract_matches_database_entry(self):
        from odoo.addons.smart_core.handlers.ui_contract_v2 import UiContractV2Handler

        role = self._role()
        role.action_new_version()
        role_action = self.env.ref("smart_construction_core.action_business_role")
        role_menu = self.env.ref("smart_construction_core.menu_business_role")
        version = role.draft_version_id
        version_action_record = self.env.ref(
            "smart_construction_core.action_business_role_version"
        )
        version_menu = self.env.ref(
            "smart_construction_core.menu_business_role_version_config"
        )
        role_capability = self.env.ref(
            "smart_construction_core.sc_cap_business_role_manage"
        ).with_user(self.admin)
        version_capability = self.env.ref(
            "smart_construction_core.sc_cap_business_role_version_manage"
        ).with_user(self.admin)

        def contract_for(model, record_id, action_id, menu_id, scene_key):
            result = UiContractV2Handler(
                env=self.Roles.env,
                su_env=self.env,
                context={"allowed_company_ids": self.company.ids},
                payload={"params": {
                    "op": "model",
                    "model": model,
                    "view_type": "form",
                    "record_id": record_id,
                    "render_profile": "edit",
                    "action_id": action_id,
                    "menu_id": menu_id,
                    "scene_key": scene_key,
                    "delivery_profile": "full",
                    "client_type": "web_pc",
                    "accepted_contract_versions": ["2.7.x"],
                }},
            ).handle()
            envelope = result.to_legacy_dict() if hasattr(result, "to_legacy_dict") else result
            self.assertTrue(envelope["ok"], envelope)
            return envelope["data"]

        role_contract = contract_for(
            "sc.business.role",
            role.id,
            role_action.id,
            role_menu.id,
            self._entry_scene_key(role_menu),
        )
        role_result = role_capability.atomic_contract_alignment(role_contract)
        self.assertEqual(
            role_result["status"],
            "MATCHED",
            role_result,
        )

        draft_contract = contract_for(
            "sc.business.role.version",
            version.id,
            version_action_record.id,
            version_menu.id,
            self._entry_scene_key(version_menu),
        )
        draft_result = version_capability.atomic_contract_alignment(draft_contract)
        self.assertEqual(
            draft_result["status"],
            "MATCHED",
            draft_result,
        )

        version.write({
            "capability_group_line_ids": [
                (0, 0, {
                    "group_xmlid": (
                        "smart_construction_core.group_sc_cap_project_user"
                    ),
                }),
            ],
        })
        applied_contract = contract_for(
            "sc.business.role.version",
            version.id,
            version_action_record.id,
            version_menu.id,
            self._entry_scene_key(version_menu),
        )
        applied_result = version_capability.atomic_contract_alignment(applied_contract)
        self.assertEqual(applied_result["status"], "MATCHED", applied_result)
        version.action_publish()
        self.assertEqual(version.state, "published")
        published_contract = contract_for(
            "sc.business.role.version",
            version.id,
            version_action_record.id,
            version_menu.id,
            self._entry_scene_key(version_menu),
        )
        published_result = version_capability.atomic_contract_alignment(
            published_contract
        )
        self.assertEqual(published_result["status"], "MATCHED", published_result)

    def test_business_role_handling_scenes_are_ordered_database_facts(self):
        expected = {
            "sc_scene_business_role_configuration": (
                "business.role.configuration",
                ("business.role.manage", "business.role_version.manage", "business.role_audit.read"),
            ),
            "sc_scene_business_role_assignment": (
                "business.role.assignment",
                ("business.role_version.manage", "business.role_assignment.manage", "business.role_audit.read"),
            ),
        }
        for xmlid, (scene_code, capability_keys) in expected.items():
            scene = self.env.ref("smart_construction_core.%s" % xmlid).with_user(
                self.admin
            )
            self.assertEqual(scene.code, scene_code)
            self.assertEqual(scene.layout, "flow")
            self.assertEqual(
                tuple(scene.tile_ids.sorted("sequence").mapped("capability_id.key")),
                capability_keys,
            )
            status, issues, validation = scene._validate_scene()
            self.assertEqual(status, "pass", issues)
            self.assertTrue(validation)

    def test_business_role_event_has_read_only_detail_contract(self):
        action = self.env.ref('smart_construction_core.action_business_role_event')
        view = self.env.ref('smart_construction_core.view_business_role_event_form')
        self.assertEqual(action.view_mode, 'tree,form')
        self.assertEqual(view.model, 'sc.business.role.event')
        arch = etree.fromstring(view.arch_db.encode())
        self.assertEqual(arch.get('create'), '0')
        self.assertEqual(arch.get('edit'), '0')
        self.assertEqual(arch.get('delete'), '0')
        self.assertTrue(arch.xpath("//field[@name='summary']"))
        self.assertFalse(arch.xpath("//field[@name='capability_keys']"))
        self.assertFalse(arch.xpath("//field[@name='details']"))

    def test_authenticated_request_chain_creates_updates_and_reads_role(self):
        from odoo.addons.smart_core.controllers.intent_dispatcher import _normalize_result_shape
        created = _normalize_result_shape(self._route_role('create', vals={
            'name': 'Routed role', 'code': 'routed_role', 'company_id': self.company.id,
        }))
        self.assertTrue(created['ok'], created)
        record_id = created['data']['id']
        updated = _normalize_result_shape(self._route_role('write', ids=[record_id],
                                                         vals={'description': 'Routed update'}))
        self.assertTrue(updated['ok'], updated)
        read = _normalize_result_shape(self._route_role('read', ids=[record_id],
            fields=['name', 'description', 'state', 'source_kind']))
        self.assertTrue(read['ok'], read)
        role = self.Roles.browse(record_id)
        self.assertEqual((role.description, role.state, role.source_kind),
                         ('Routed update', 'enabled', 'enterprise'))
        denied = _normalize_result_shape(self._route_role('write', ids=[record_id],
                                                         vals={'state': 'disabled'}))
        self.assertFalse(denied['ok'], denied)
        self.assertEqual(role.state, 'enabled')
        foreign = _normalize_result_shape(self._route_role('create', vals={
            'name': 'Foreign routed role', 'code': 'foreign_routed_role',
            'company_id': self.other.id}))
        self.assertFalse(foreign['ok'], foreign)
        self.assertFalse(self.env['sc.business.role'].search([('code', '=', 'foreign_routed_role')]))
        deleted = _normalize_result_shape(self._route_role('unlink', ids=[record_id]))
        self.assertTrue(deleted['ok'], deleted)
        self.assertFalse(role.exists())

    def test_configuration_admin_creates_draft_without_platform_admin(self):
        role = self._role()
        self.assertFalse(self.admin.has_group('base.group_system'))
        self.assertEqual((role.state, bool(role.current_version_id)), ('enabled', False))

    def test_api_create_leaves_readonly_defaults_to_native_model(self):
        handler = ApiDataHandler(self.Roles.env)
        result = handler._op_create('sc.business.role', {'vals': {
            'name': 'API role', 'code': 'api_role', 'company_id': self.company.id,
        }}, dict(self.Roles.env.context), False)
        self.assertIsInstance(result, tuple, result)
        data, meta = result
        role = self.Roles.browse(data['id'])
        self.assertEqual(meta['op'], 'create')
        self.assertEqual((role.name, role.state, role.source_kind),
                         ('API role', 'enabled', 'enterprise'))
        self.assertFalse(role.current_version_id)
        updated = handler._op_write('sc.business.role', {
            'ids': role.ids, 'vals': {'description': 'Updated through native proxy'},
        }, dict(self.Roles.env.context), False)
        self.assertIsInstance(updated, tuple, updated)
        self.assertEqual(role.description, 'Updated through native proxy')
        rejected = handler._op_write('sc.business.role', {
            'ids': role.ids, 'vals': {'state': 'disabled'},
        }, dict(self.Roles.env.context), False)
        self.assertFalse(rejected['ok'])
        self.assertEqual(rejected['error']['reason_code'], 'PERMISSION_DENIED')
        self.assertEqual(role.state, 'enabled')
        role.unlink()
        self.assertFalse(role.exists())

    def test_api_create_still_rejects_explicit_system_owned_fields(self):
        handler = ApiDataHandler(self.Roles.env)
        for field, value in (('state', 'enabled'), ('source_kind', 'enterprise')):
            with self.subTest(field=field):
                code = 'api_forged_' + field
                result = handler._op_create('sc.business.role', {'vals': {
                    'name': 'Forbidden API role', 'code': code,
                    'company_id': self.company.id, field: value,
                }}, dict(self.Roles.env.context), False)
                self.assertIsInstance(result, dict, result)
                self.assertFalse(result['ok'])
                self.assertEqual(result['error']['reason_code'], 'PERMISSION_DENIED')
                self.assertFalse(self.Roles.search([('code', '=', code)]))

    def test_api_role_assignment_does_not_write_related_company_scope(self):
        self.env['sc.business.role'].import_product_default_roles(
            company_ids=[self.company.id],
        )
        role = self.env['sc.business.role'].search([
            ('company_id', '=', self.company.id),
            ('code', '=', 'pm'),
        ], limit=1)
        self.assertTrue(role)
        subject = self._subject('api_role_assignment_subject')
        handler = ApiDataHandler(self.Roles.env)
        result = handler._op_create('sc.user.role.assignment', {'vals': {
            'role_id': role.id,
            'user_id': subject.id,
        }}, dict(self.Roles.env.context), False)
        self.assertIsInstance(result, tuple, result)
        data, meta = result
        self.assertEqual(meta['op'], 'create')
        assignment = self.env['sc.user.role.assignment'].browse(
            data['id']
        )
        self.assertEqual(assignment.company_id, self.company)
        self.assertEqual(assignment.user_id, subject)
        self.assertEqual(assignment.role_id, role)
        self.assertEqual(assignment.state, 'draft')
        roots = role.current_version_id._grant_roots()
        self.assertIsInstance(roots, list)
        self.assertEqual(
            set(roots),
            set(role.current_version_id.authority_snapshot['roots']),
        )

    def test_product_default_role_assignment_activates_from_native_group_graph(self):
        self.env['sc.business.role'].import_product_default_roles(
            company_ids=[self.company.id],
        )
        role = self.env['sc.business.role'].search([
            ('company_id', '=', self.company.id),
            ('code', '=', 'pm'),
        ], limit=1)
        self.assertTrue(role)
        user = self._subject('product_default_pm_subject')
        assignment = self._assignment(role, user)

        assignment.action_activate()

        self.assertEqual(assignment.state, 'active')
        self.assertIn(
            assignment._source(),
            assignment.user_id.sudo().sc_group_authority_state['sources'],
        )

    def test_product_default_roles_are_materialized_as_tenant_copies(self):
        catalog = load_product_default_roles(self.env)
        enterprise_definitions = [
            row for row in catalog["roles"]
            if row.get("enterprise_role") is True
        ]
        special_codes = {
            row["role_code"] for row in catalog["roles"]
            if row.get("enterprise_role") is not True
        }
        self.assertIn(
            "purchase_manager",
            {row["role_code"] for row in enterprise_definitions},
        )
        self.assertEqual(
            special_codes,
            {"system_admin", "experience", "business_full"},
        )
        result = self.env['sc.business.role'].import_product_default_roles(
            company_ids=[self.company.id, self.other.id],
        )
        self.assertEqual(result["company_count"], 2)
        self.assertEqual(result["role_count"], len(enterprise_definitions))
        Replay = self.env['sc.business.role'].import_product_default_roles(
            company_ids=[self.company.id, self.other.id],
        )
        self.assertEqual(Replay["created_roles"], 0)
        self.assertEqual(Replay["product_versions_created"], 0)
        for company in (self.company, self.other):
            roles = self.env['sc.business.role'].search([
                ("company_id", "=", company.id),
                ("source_kind", "=", PRODUCT_DEFAULT_SOURCE),
            ])
            self.assertEqual(set(roles.mapped("code")), {
                row["role_code"] for row in enterprise_definitions
            })
            for role in roles:
                definition = product_default_role(role.code, self.env)
                self.assertEqual(role.name, definition["label"])
                self.assertEqual(role.description, definition["description"])
                self.assertEqual(role.source_key, role.code)
                self.assertTrue(role.current_version_id)
                self.assertEqual(role.current_version_id.state, "published")
                self.assertEqual(role.current_version_id.source_kind, PRODUCT_DEFAULT_SOURCE)
                self.assertEqual(
                    role.current_version_id.source_digest,
                    definition["source_digest"],
                )
                self.assertEqual(
                    definition["company_scope_mode"],
                    "authorized_companies",
                )
                self.assertEqual(definition["operation_strategy_scope"], "all")
                self.assertTrue(role.current_version_id.authority_snapshot["roots"])
                snapshot = role.current_version_id.authority_snapshot
                self.assertEqual(
                    set(snapshot["capability_group_xmlids"]),
                    set(definition["capability_group_xmlids"]),
                )
                self.assertEqual(
                    set(definition["business_capabilities"]),
                    set(definition["capability_facts"]),
                )
                selectable = capability_registry.selectable_capability_group_xmlids(
                    self.env
                )
                self.assertEqual(
                    set(role.current_version_id.capability_group_line_ids.mapped(
                        "group_xmlid"
                    )),
                    set(definition["capability_group_xmlids"]) & selectable,
                )
                self.assertEqual(
                    snapshot["company_scope_mode"],
                    definition["company_scope_mode"],
                )
                self.assertEqual(
                    snapshot["operation_strategy_scope"],
                    definition["operation_strategy_scope"],
                )
                self.assertTrue(snapshot["enterprise_role"])
                self.assertEqual(
                    snapshot["prohibited_responsibilities"],
                    definition["prohibited_responsibilities"],
                )
                self.assertEqual(
                    snapshot["project_amount_access"],
                    definition["project_amount_access"],
                )
                self.assertEqual(
                    snapshot["project_data_scope"],
                    definition["project_data_scope"],
                )
                self.assertEqual(
                    snapshot["approval_handling"],
                    definition["approval_handling"],
                )
                self.assertEqual(
                    set(role.current_version_id._grant_roots()),
                    set(snapshot["roots"]),
                )
                self.assertEqual(snapshot["authority_snapshot_schema_version"], 2)
                self.assertIsInstance(snapshot["acl"], list)
                self.assertEqual(
                    set(snapshot["capability_group_facts"]),
                    set(definition["capability_group_xmlids"]),
                )

    def test_purchase_role_summary_includes_duties_and_workbench_scene(self):
        self.env['sc.business.role'].import_product_default_roles(
            company_ids=[self.company.id],
        )
        role = self.Roles.search([
            ('company_id', '=', self.company.id),
            ('code', '=', 'purchase_user'),
        ]).ensure_one()
        version = role.current_version_id
        snapshot = version.sudo().authority_snapshot
        purchase_group = 'smart_construction_core.group_sc_cap_purchase_user'
        self.assertIn(purchase_group, snapshot['capability_group_xmlids'])
        self.assertIn('work.my_queue', snapshot['handling_capability_keys'])

        purchase_label = next(fact['label'] for fact in snapshot['business_capability_facts'].values()
                              if fact.get('group_xmlid') == purchase_group)
        workbench_label = snapshot['handling_capability_facts']['work.my_queue']['label']
        labels = role.current_capabilities_text.splitlines()
        self.assertIn(purchase_label, labels)
        self.assertIn(workbench_label, labels)
        self.assertEqual(len(labels), len(set(labels)))

    def test_product_default_role_capability_closure_is_exact(self):
        with self.assertRaisesRegex(
            ValueError,
            "PRODUCT_DEFAULT_ROLE_CAPABILITY_CLOSURE_MISMATCH",
        ):
            _group_authority(
                self.env,
                ["smart_construction_core.group_sc_role_project_user"],
                ["project.view"],
            )

    def test_product_default_snapshot_rejects_native_graph_drift(self):
        self.env['sc.business.role'].import_product_default_roles(
            company_ids=[self.company.id],
        )
        role = self.env['sc.business.role'].search([
            ("company_id", "=", self.company.id),
            ("code", "=", "project_member"),
        ], limit=1)
        extra = self.env['res.groups'].create({'name': 'Product graph drift'})
        self.env.ref(
            'smart_construction_core.group_sc_cap_project_read'
        ).write({
            'implied_ids': [(4, extra.id)],
        })
        with self.assertRaisesRegex(ValidationError, '继承图'):
            role.current_version_id._grant_roots()

    def test_product_default_snapshot_rejects_acl_drift(self):
        self.env['sc.business.role'].import_product_default_roles(
            company_ids=[self.company.id],
        )
        role = self.env['sc.business.role'].search([
            ("company_id", "=", self.company.id),
            ("code", "=", "project_member"),
        ], limit=1)
        self.env['ir.model.access'].create({
            'name': 'Product ACL drift',
            'model_id': self.env['ir.model']._get_id('sc.equipment.price'),
            'group_id': self.env.ref(
                'smart_construction_core.group_sc_cap_project_read'
            ).id,
            'perm_read': True,
            'perm_write': False,
            'perm_create': False,
            'perm_unlink': False,
        })
        with self.assertRaisesRegex(ValidationError, 'ACL'):
            role.current_version_id._grant_roots()

    def test_first_product_default_assignment_completes_installed_acl_authority(self):
        self.env['sc.business.role'].import_product_default_roles(
            company_ids=[self.company.id],
        )
        role = self.env['sc.business.role'].search([
            ("company_id", "=", self.company.id),
            ("code", "=", "project_member"),
        ], limit=1)
        self.assertTrue(role)
        previous_version = role.current_version_id
        previous_snapshot = deepcopy(previous_version.sudo().authority_snapshot)
        self.assertFalse(role.assignment_ids)

        access = self.env['ir.model.access'].create({
            'name': 'Completed module authority',
            'model_id': self.env['ir.model']._get_id('sc.equipment.price'),
            'group_id': self.env.ref(
                'smart_construction_core.group_sc_cap_project_read'
            ).id,
            'perm_read': True,
            'perm_write': False,
            'perm_create': False,
            'perm_unlink': False,
        })
        self.env['ir.model.data'].create({
            'module': 'base',
            'name': 'test_completed_product_role_authority',
            'model': 'ir.model.access',
            'res_id': access.id,
        })

        assignment = self._assignment(role, self._subject(
            'first_product_default_assignment'
        ))

        role.invalidate_recordset(['current_version_id'])
        self.assertNotEqual(role.current_version_id, previous_version)
        self.assertEqual(assignment.version_id, role.current_version_id)
        self.assertEqual(
            previous_version.sudo().authority_snapshot,
            previous_snapshot,
        )
        self.assertIn(
            access.id,
            [
                row[0]
                for row in role.current_version_id.sudo()
                .authority_snapshot['acl']
            ],
        )

    def test_product_default_operation_user_is_responsibility_not_department(self):
        definition = product_default_role("operation_user", self.env)
        self.assertEqual(definition["label"], "经营经办")

    def test_tenant_edits_are_local_and_product_default_can_be_restored(self):
        self.env['sc.business.role'].import_product_default_roles(
            company_ids=[self.company.id, self.other.id],
        )
        definition = product_default_role("project_member", self.env)
        role = self.env['sc.business.role'].search([
            ("company_id", "=", self.company.id),
            ("code", "=", definition["role_code"]),
        ], limit=1)
        other_role = self.env['sc.business.role'].search([
            ("company_id", "=", self.other.id),
            ("code", "=", definition["role_code"]),
        ], limit=1)
        product_version = role.current_version_id
        other_product = self.env['sc.business.role'].search([
            ("company_id", "=", self.company.id),
            ("source_kind", "=", PRODUCT_DEFAULT_SOURCE),
            ("code", "!=", definition["role_code"]),
        ], limit=1)
        other_product_original_name = other_product.name
        other_product.with_user(self.admin).write({"name": "Other tenant edit"})
        role.with_user(self.admin).write({
            "name": "Tenant project member",
            "description": "Tenant-owned edit",
        })
        self.assertEqual(role.name, "Tenant project member")
        self.assertEqual(product_default_role("project_member", self.env)["label"], definition["label"])
        self.assertEqual(other_role.name, definition["label"])

        with self._qualified_mapping():
            custom_version = self._version(role)
            custom_version.action_publish()
        self.assertEqual(role.current_version_id, custom_version)

        role.with_user(self.admin).action_reset_product_default()
        self.assertEqual(role.name, definition["label"])
        self.assertEqual(role.description, definition["description"])
        self.assertEqual(role.current_version_id, product_version)
        self.assertEqual(custom_version.state, "published")
        self.assertEqual(other_role.name, definition["label"])
        self.assertEqual(other_product.name, "Other tenant edit")
        self.assertNotEqual(other_product.name, other_product_original_name)

    def test_tenant_custom_role_cannot_claim_product_default_code(self):
        definition = load_product_default_roles(self.env)["roles"][0]
        with self.assertRaises(ValidationError):
            self.Roles.create({
                "name": "Code collision",
                "code": definition["role_code"],
                "company_id": self.company.id,
            })
        custom = self.Roles.create({
            "name": "Tenant custom",
            "code": "tenant_custom_role",
            "company_id": self.company.id,
        })
        self.assertEqual(custom.source_kind, "enterprise")
        self.assertFalse(custom.source_key)

    def test_native_batch_load_creates_roles(self):
        result = self.Roles.load(['name', 'code'], [['Observer', 'observer'], ['Coordinator', 'coordinator']])
        self.assertFalse(result['messages'], result)
        roles = self.Roles.browse(result['ids'])
        self.assertEqual(len(roles), 2)
        self.assertEqual(set(roles.mapped('state')), {'enabled'})
        self.assertEqual(roles.company_id, self.company)

    def test_native_import_cannot_publish_or_forge_version(self):
        for field, value in [('state', 'published'), ('current_version_id', '9')]:
            with self.subTest(field=field):
                result = self.Roles.load(['name', 'code', field], [['Forged', 'forged_' + field, value]])
                self.assertFalse(result['ids'], result)
                self.assertTrue(result['messages'], result)
                self.assertFalse(self.Roles.search([('code', '=', 'forged_' + field)]))

    def test_cross_company_create_and_read_are_denied(self):
        with self.assertRaises(AccessError):
            self.Roles.create({'name': 'Foreign', 'code': 'foreign', 'company_id': self.other.id})
        foreign = self.env['sc.business.role'].create({'name': 'Foreign', 'code': 'foreign', 'company_id': self.other.id})
        self.assertFalse(self.Roles.search([('id', '=', foreign.id)]))
        with self.assertRaises(AccessError):
            foreign.with_user(self.admin).read(['name'])

    def test_empty_role_cannot_publish(self):
        role = self._role()
        with self.assertRaises(UserError):
            self.env['sc.business.role.version'].with_user(self.admin).create({'role_id': role.id}).action_publish()
        self.assertEqual((role.state, bool(role.current_version_id)), ('enabled', False))
        self.assertFalse(role.assignment_ids)

    def test_custom_role_business_duty_grants_native_capability(self):
        role = self._role()
        version = self.env['sc.business.role.version'].with_user(self.admin).create({
            'role_id': role.id,
            'capability_group_line_ids': [
                (0, 0, {
                    'group_xmlid': 'smart_construction_core.group_sc_cap_project_read',
                }),
            ],
        })
        version.action_publish()

        user = self._subject('custom_role_group_subject')
        assignment = self._assignment(role, user)
        assignment.action_activate()

        self.assertTrue(user.has_group('smart_construction_core.group_sc_cap_project_read'))
        self.assertFalse(user.has_group('smart_construction_core.group_sc_cap_project_user'))
        self.assertFalse(user.has_group('smart_construction_core.group_sc_cap_finance_read'))
        self.assertTrue(
            self.env['project.project'].with_user(user).check_access_rights(
                'read', raise_exception=False
            )
        )
        self.assertEqual(role.configuration_state, 'effective')

    def test_custom_role_cannot_select_internal_capability_groups(self):
        role = self._role()
        internal_group = (
            'smart_construction_core.group_sc_cap_business_config_admin'
        )
        self.assertNotIn(
            internal_group,
            capability_registry.selectable_capability_group_xmlids(self.env),
        )
        with self.assertRaises(ValidationError):
            self.env['sc.business.role.version'].with_user(self.admin).create({
                'role_id': role.id,
                'capability_group_line_ids': [
                    (0, 0, {'group_xmlid': internal_group}),
                ],
            })

    def test_custom_role_cannot_bypass_capability_groups_with_base_groups(self):
        role = self._role()
        version = self._version(role)
        odoo_models.Model.write(version.sudo(), {
            'base_group_xmlids': [
                'smart_construction_core.group_sc_role_cost_user',
            ],
        })
        with self.assertRaisesRegex(
            ValidationError,
            '必须通过产品能力组配置',
        ):
            version.action_publish()

    def test_business_role_page_uses_roles_not_native_groups(self):
        user = self._subject('data_permission_role_surface')
        action = user.with_user(self.admin).action_sc_manage_business_roles()
        self.assertEqual(action['res_model'], 'sc.user.role.assignment')
        self.assertEqual(action['domain'], [('user_id', '=', user.id)])
        self.assertEqual(action['context']['default_user_id'], user.id)
        self.assertEqual(
            self.env.ref(
                'smart_construction_core.view_sc_user_business_role_assignment_form'
            ).model,
            'sc.user.role.assignment',
        )
        draft_role = self.Roles.create({
            'name': 'Unconfigured role',
            'code': 'unconfigured_role',
            'company_id': self.company.id,
        })
        with self.assertRaisesRegex(ValidationError, '已发布版本'):
            self._assignment(draft_role, user)
        self.assertEqual(draft_role.configuration_state, 'unconfigured')

    def test_import_cannot_forge_assignment_state(self):
        role = self._role()
        result = self.env['sc.user.role.assignment'].with_user(self.admin).load(
            ['role_id/.id', 'user_id/.id', 'state'], [[str(role.id), str(self.admin.id), 'active']],
        )
        self.assertFalse(result['ids'], result)
        self.assertTrue(result['messages'], result)
        self.assertFalse(role.assignment_ids)

    def test_audit_cannot_be_forged(self):
        with self.assertRaises(AccessError):
            self.env['sc.business.role.event'].with_user(self.admin).create({
                'company_id': self.company.id, 'actor_id': self.admin.id,
                'action': 'publish',
            })


    def _qualified_mapping(self):
        # Isolate platform mapping mutations; the unpatched journey below checks
        # production admission and the real native navigation/access boundary.
        contract = deepcopy(AUTHORIZATIONS['project.list.open'])
        contract['state'] = 'verified'
        return patch.dict(AUTHORIZATIONS, {'project.list.open': contract})

    def _version(self, role):
        return self.env['sc.business.role.version'].with_user(self.admin).create({
            'role_id': role.id,
            'capability_group_line_ids': [
                (0, 0, {
                    'group_xmlid': 'smart_construction_core.group_sc_cap_project_read',
                }),
            ],
        })

    def _subject(self, login='role_version_subject'):
        return self.env['res.users'].with_context(no_reset_password=True).create({
            'name': login, 'login': login, 'company_id': self.company.id,
            'company_ids': [(6, 0, self.company.ids)],
            'groups_id': [(6, 0, self.env.ref('base.group_user').ids)],
        })

    def _assignment(self, role, user):
        return self.env['sc.user.role.assignment'].with_user(self.admin).create({
            'role_id': role.id, 'user_id': user.id,
        })

    def test_publication_is_separate_from_existing_user_effect(self):
        with self._qualified_mapping():
            role = self._role()
            v1 = self._version(role)
            v1.action_publish()
            user = self._subject()
            assignment = self._assignment(role, user)
            assignment.action_activate()
            before = deepcopy(user.sc_group_authority_state)
            v2 = self._version(role)
            v2.action_publish()
            self.assertEqual(role.current_version_id, v2)
            self.assertEqual(assignment.version_id, v1)
            self.assertEqual(user.sc_group_authority_state, before)
            self.assertEqual(self._assignment(role, self._subject('new_version_user')).version_id, v2)

    def test_custom_role_selects_published_product_handling_capability(self):
        from ..services.handling_capability_catalog import (
            handling_capability_catalog,
        )

        handling = handling_capability_catalog(self.env)
        self.assertTrue(handling)
        selected = handling[0]
        role = self._role()
        version = self.env['sc.business.role.version'].with_user(self.admin).create({
            'role_id': role.id,
            'capability_line_ids': [
                (0, 0, {'capability_key': selected['key']}),
            ],
        })
        version.action_publish()
        snapshot = version.sudo().authority_snapshot
        self.assertEqual(snapshot['handling_capability_keys'], [selected['key']])
        self.assertEqual(
            snapshot['industry_capabilities'],
            selected['industry_capabilities'],
        )
        self.assertEqual(
            sorted(snapshot['capability_group_xmlids']),
            sorted(selected['native_capability_group_xmlids']),
        )
        self.assertEqual(version.capability_line_ids.mapped('capability_key'), [selected['key']])

    def test_default_role_adjustment_updates_only_confirmed_users(self):
        self.env['sc.business.role'].import_product_default_roles(
            company_ids=self.company.ids, role_codes=['executive'],
        )
        role = self.Roles.search([
            ('company_id', '=', self.company.id), ('code', '=', 'executive'),
        ])
        previous = role.current_version_id
        people = [self._subject('executive_role_' + tag) for tag in ('selected', 'unselected', 'overlap')]
        assignments = self.env['sc.user.role.assignment'].browse(
            [self._assignment(role, person).id for person in people],
        ).with_user(self.admin)
        assignments.action_activate()

        other = self.Roles.create({'name': 'Independent contract reader', 'code': 'other_contract_reader'})
        self.env['sc.business.role.version'].with_user(self.admin).create({
            'role_id': other.id,
            'capability_group_line_ids': [(0, 0, {
                'group_xmlid': 'smart_construction_core.group_sc_cap_contract_read',
            })],
        }).action_publish()
        self._assignment(other, people[2]).action_activate()

        action = role.action_new_version()
        self.assertEqual(action['res_model'], role._name)
        self.assertEqual(action['res_id'], role.id)
        configured = role.draft_version_id
        self.assertEqual(configured.sudo().base_group_xmlids, ['base.group_user'])
        self.assertIn(
            'smart_construction_core.group_sc_cap_contract_read',
            configured.capability_group_line_ids.mapped('group_xmlid'),
        )
        configured.write({'capability_group_line_ids': [(5, 0, 0)]})
        action = role.action_review_draft()
        batch = self.env[action['res_model']].with_user(self.admin).browse(action['res_id'])
        self.assertEqual(batch.state, 'draft')
        self.assertEqual(role.current_version_id, previous)
        self.assertEqual(assignments.version_id, previous)
        batch.action_preview()
        self.assertEqual(batch.assignment_ids, assignments)
        batch.action_cancel()
        self.assertEqual(role.current_version_id, previous)
        self.assertEqual(assignments.version_id, previous)

        action = role.action_review_draft()
        batch = self.env[action['res_model']].with_user(self.admin).browse(action['res_id'])
        batch.write({'publication_scope': 'selected', 'assignment_ids': [
            (6, 0, assignments[0:1].ids + assignments[2:3].ids),
        ]})
        batch.action_preview()
        self.assertIn('其他企业角色', batch.impact_text)
        self.assertEqual(role.current_version_id, previous)
        self.assertEqual(assignments.version_id, previous)
        batch.action_execute()
        self.assertEqual(batch.state, 'done', batch.result_text)
        self.assertEqual(role.current_version_id, configured)
        assignments.invalidate_recordset()
        self.assertEqual(assignments[0].version_id, role.current_version_id)
        self.assertEqual(assignments[1].version_id, previous)
        self.assertEqual(assignments[2].version_id, role.current_version_id)
        self.assertEqual(role.pending_user_count, 1)

        future = self._subject('executive_role_future')
        self._assignment(role, future).action_activate()
        contract = self.env['construction.contract']
        for user in (people[0], future):
            self.assertTrue(user.has_group('base.group_user'))
            self.assertFalse(user.has_group('smart_construction_core.group_sc_role_executive'))
            for model in ('construction.contract', 'payment.request', 'purchase.order'):
                self.assertFalse(self.env[model].with_user(user).check_access_rights('read', False))
        self.assertTrue(contract.with_user(people[1]).check_access_rights('read', False))
        self.assertTrue(contract.with_user(people[2]).check_access_rights('read', False))

    def test_custom_role_assignment_wizard_authorizes_multiple_users(self):
        role = self._role()
        version = self._version(role)
        version.action_publish()
        users = self._subject('role_wizard_one') | self._subject('role_wizard_two')
        wizard = self.env['sc.business.role.assignment.wizard'].with_user(
            self.admin
        ).with_context(allowed_company_ids=self.company.ids).create({
            'role_id': role.id,
            'user_ids': [(6, 0, users.ids)],
        })

        wizard.action_confirm()

        assignments = self.env['sc.user.role.assignment'].search([
            ('role_id', '=', role.id),
            ('user_id', 'in', users.ids),
        ])
        self.assertEqual(len(assignments), 2)
        self.assertEqual(set(assignments.mapped('state')), {'active'})
        for user in users:
            self.assertTrue(
                user.has_group('smart_construction_core.group_sc_cap_project_read')
            )

    def test_role_operator_views_do_not_expose_version_management(self):
        role_view = etree.fromstring(self.env.ref(
            'smart_construction_core.view_business_role_form'
        ).arch)
        role_fields = set(role_view.xpath('.//field/@name'))
        self.assertNotIn('version_ids', role_fields)
        self.assertNotIn('current_version_id', role_fields)
        role_buttons = set(role_view.xpath('.//button/@name'))
        self.assertTrue({
            'action_new_version',
            'action_publish_draft',
            'action_discard_draft',
            'action_assign_users',
            'action_update_assigned_users',
            'action_open_role_assignments',
        }.issubset(role_buttons))

        assignment_view = etree.fromstring(self.env.ref(
            'smart_construction_core.view_user_role_assignment_form'
        ).arch)
        version_fields = assignment_view.xpath('.//field[@name="version_id"]')
        self.assertEqual(len(version_fields), 1)
        self.assertEqual(version_fields[0].get('invisible'), '1')

    def test_published_version_and_its_lines_are_immutable(self):
        with self._qualified_mapping():
            role = self._role()
            version = self._version(role)
            version.action_publish()
            for operation in (
                lambda: version.write({'description': 'rewrite'}),
                lambda: version.write({'state': 'draft'}),
                lambda: version.unlink(),
                lambda: version.capability_group_line_ids.unlink(),
                lambda: version.capability_group_line_ids.write({
                    'group_xmlid': 'smart_construction_core.group_sc_cap_project_user',
                }),
            ):
                with self.assertRaises(UserError):
                    operation()
            role.write({'name': 'Renamed role', 'description': 'Updated identity description'})
            self.assertEqual(version.state, 'published')
            self.assertEqual(version.published_role_name, 'Project observer')
            self.assertIn('SC 能力 - 项目中心只读', version.published_capabilities_text)

    def test_assignment_version_cannot_be_changed_by_crud(self):
        with self._qualified_mapping():
            role = self._role()
            v1 = self._version(role)
            v1.action_publish()
            assignment = self._assignment(role, self._subject())
            v2 = self._version(role)
            v2.action_publish()
            with self.assertRaises(AccessError):
                assignment.write({'version_id': v2.id})
            self.assertEqual(assignment.version_id, v1)

    def test_role_scope_filters_company_operation_and_project_records(self):
        from ..services.project_entry_context_service import (
            ProjectEntryContextService,
        )

        role = self._role()
        version = self.env['sc.business.role.version'].with_user(self.admin).create({
            'role_id': role.id,
            'company_scope_mode': 'role_company',
            'operation_strategy_scope': 'joint',
            'capability_group_line_ids': [
                (0, 0, {
                    'group_xmlid': 'smart_construction_core.group_sc_cap_project_read',
                }),
            ],
        })
        version.action_publish()
        user = self._subject('role_scope_subject')
        assignment = self._assignment(role, user)
        assignment.action_activate()

        self.assertEqual(
            user._sc_business_role_company_ids(),
            [self.company.id],
        )
        self.assertEqual(
            user._sc_business_role_operation_strategies(self.company.id),
            ['joint'],
        )
        direct = self.env['project.project'].create({
            'name': 'Role scope direct project',
            'company_id': self.company.id,
            'user_id': user.id,
            'operation_strategy': 'direct',
        })
        joint = self.env['project.project'].create({
            'name': 'Role scope joint project',
            'company_id': self.company.id,
            'user_id': user.id,
            'operation_strategy': 'joint',
        })
        visible = self.env['project.project'].with_user(user).search([
            ('id', 'in', (direct | joint).ids),
        ])
        self.assertNotIn(direct, visible)
        self.assertIn(joint, visible)

        service = ProjectEntryContextService(
            user.with_user(user).with_context(
                allowed_company_ids=self.company.ids,
            ).env
        )
        self.assertEqual(
            [row['company_id'] for row in service._company_options()],
            [self.company.id],
        )
        self.assertEqual(
            [
                row['operation_strategy']
                for row in service._operation_options({
                    'company_id': self.company.id,
                })
            ],
            ['joint'],
        )

    def test_group_graph_change_blocks_published_role_grant(self):
        version = self._version(self._role())
        version.action_publish()
        extra = self.env['res.groups'].create({'name': 'Drift authority'})
        self.env.ref('smart_construction_core.group_sc_cap_project_read').write({
            'implied_ids': [(4, extra.id)],
        })
        with self.assertRaisesRegex(UserError, '发布快照|继承图'):
            version._grant_roots()

    def test_capability_group_cannot_indirectly_include_config_admin(self):
        version = self._version(self._role())
        bridge = self.env['res.groups'].create({'name': 'Indirect config bridge'})
        bridge.write({
            'implied_ids': [(
                4,
                self.env.ref(
                    'smart_construction_core.group_sc_cap_business_config_admin'
                ).id,
            )],
        })
        self.env.ref('smart_construction_core.group_sc_cap_project_read').write({
            'implied_ids': [(4, bridge.id)],
        })
        with self.assertRaisesRegex(ValidationError, '平台管理员特权'):
            version.action_publish()
        self.assertEqual(version.state, 'draft')

    def test_capability_group_cannot_directly_include_config_admin(self):
        version = self._version(self._role())
        self.env.ref('smart_construction_core.group_sc_cap_project_read').write({
            'implied_ids': [(
                4,
                self.env.ref(
                    'smart_construction_core.group_sc_cap_config_admin'
                ).id,
            )],
        })
        with self.assertRaisesRegex(ValidationError, '平台管理员特权'):
            version.action_publish()
        self.assertEqual(version.state, 'draft')

    def test_acl_change_after_publication_blocks_grant(self):
        version = self._version(self._role())
        version.action_publish()
        self.env['ir.model.access'].create({
            'name': 'Drifted equipment visibility',
            'model_id': self.env['ir.model']._get_id('sc.equipment.price'),
            'group_id': self.env.ref('smart_construction_core.group_sc_cap_project_read').id,
            'perm_read': True,
            'perm_write': False,
            'perm_create': False,
            'perm_unlink': False,
        })
        with self.assertRaisesRegex(UserError, '发布快照|ACL'):
            version._grant_roots()

    def test_new_version_rejects_legacy_capability_producers(self):
        role = self._role()
        valid = self.env['sc.business.role.version'].with_user(self.admin).create({
            'role_id': role.id,
            'capability_group_line_ids': [
                (0, 0, {
                    'group_xmlid': 'smart_construction_core.group_sc_cap_project_read',
                }),
            ],
        })
        self.assertEqual(
            valid.capability_group_line_ids.mapped('group_xmlid'),
            ['smart_construction_core.group_sc_cap_project_read'],
        )
        with self.assertRaises(AccessError):
            self.env['sc.business.role.version'].with_user(self.admin).create({
                'role_id': role.id,
                'capability_line_ids': [
                    (0, 0, {'capability_key': 'project.list.open'}),
                ],
            })
    def test_business_duties_are_native_groups_and_user_labels_hide_xmlids(self):
        version = self._version(self._role())
        version.action_publish()
        self.assertEqual(
            version.authority_snapshot['capability_group_xmlids'],
            ['smart_construction_core.group_sc_cap_project_read'],
        )
        fact = version.authority_snapshot['capability_group_facts'][
            'smart_construction_core.group_sc_cap_project_read'
        ]
        self.assertEqual(fact['label'], 'SC 能力 - 项目中心只读')
        choices = dict(
            self.env['sc.business.role.capability.group']._fields[
                'group_xmlid'
            ]._description_selection(self.env)
        )
        self.assertEqual(choices[
            'smart_construction_core.group_sc_cap_project_read'
        ], '查看项目及项目进度')

    def test_capability_group_metadata_is_explicit_native_group_data(self):
        rows = capability_registry.selectable_capability_groups(self.env)
        self.assertEqual(len(rows), 43)
        self.assertEqual(len({row["key"] for row in rows}), 43)
        self.assertEqual(
            [row["key"] for row in rows[:3]],
            ["project.view", "project.operate", "project.approve"],
        )
        self.assertNotIn(
            "smart_construction_core.group_sc_cap_business_config_admin",
            {row["xmlid"] for row in rows},
        )
        for row in rows:
            self.assertTrue(row["label"], row)
            self.assertTrue(row["description"], row)
            self.assertTrue(row["surface"], row)
            self.assertIsInstance(row["sequence"], int)
            self.assertEqual(
                self.env.ref(row["xmlid"])._name,
                "res.groups",
            )

    def test_each_business_capability_has_a_native_permission_carrier(self):
        rows = capability_registry.selectable_capability_groups(self.env)
        access_group_ids = set(
            self.env["ir.model.access"].sudo().search([
                ("active", "=", True),
            ]).mapped("group_id").ids
        )
        menu_group_ids = set(
            self.env["ir.ui.menu"].sudo().search([]).mapped("groups_id").ids
        )
        action_group_ids = set()
        for model_name in (
            "ir.actions.act_window",
            "ir.actions.server",
            "ir.actions.client",
            "ir.actions.report",
        ):
            model = self.env[model_name]
            if "groups_id" not in model._fields:
                continue
            action_group_ids.update(
                model.sudo().search([]).mapped("groups_id").ids
            )
        carrier_ids = access_group_ids | menu_group_ids | action_group_ids
        uncovered = []
        for row in rows:
            group = self.env.ref(row["xmlid"]).sudo()
            closure = group | group.trans_implied_ids
            if not carrier_ids.intersection(closure.ids):
                uncovered.append(row["key"])
        self.assertEqual(uncovered, [])

    def test_active_business_menus_are_reachable_from_capability_closure(self):
        capability_groups = self.env["res.groups"].sudo().search([
            ("sc_business_capability_selectable", "=", True),
        ])
        capability_closure_ids = set(
            (capability_groups | capability_groups.trans_implied_ids).ids
        )
        admin_group_ids = set(
            self.env["res.groups"].sudo().browse([
                self.env.ref(xmlid).id
                for xmlid in (
                    "base.group_system",
                    "base.group_erp_manager",
                    "smart_core.group_smart_core_admin",
                    "smart_construction_core.group_sc_cap_business_config_admin",
                    "smart_construction_core.group_sc_cap_config_admin",
                )
            ]).ids
        )
        uncovered = []
        menus = self.env["ir.ui.menu"].sudo().search([
            ("active", "=", True),
            ("action", "!=", False),
        ])
        for menu in menus:
            action = menu.action.sudo()
            required = set(menu.groups_id.ids)
            required.update(
                getattr(action, "groups_id", self.env["res.groups"]).ids
            )
            if not required or required.intersection(admin_group_ids):
                continue
            if not required.issubset(capability_closure_ids):
                missing_groups = self.env["res.groups"].sudo().browse(
                    sorted(required - capability_closure_ids)
                )
                missing_external = missing_groups.get_external_id()
                uncovered.append((
                    menu.complete_name,
                    [
                        missing_external.get(group.id) or group.display_name
                        for group in missing_groups
                    ],
                ))
        self.assertEqual(uncovered, [])

    def test_default_role_menus_and_model_acl_use_the_same_capability_closure(self):
        catalog = load_product_default_roles(self.env)
        policy = json.loads((
            Path(__file__).resolve().parents[1]
            / "data/formal_business_product_menu_policy_v1.json"
        ).read_text(encoding="utf-8"))
        product = next(
            row for row in policy["products"]
            if row.get("product_key") == "construction.standard"
        )
        formal_menu_xmlids = {
            str(row.get("menu_xmlid") or "").strip()
            for group in product.get("menu_groups") or []
            for row in group.get("menus") or []
            if str(row.get("menu_xmlid") or "").strip()
        }
        self.assertTrue(formal_menu_xmlids)
        users = self.env["res.users"].with_context(
            no_reset_password=True
        )
        for definition in catalog["roles"]:
            if not definition["business_capabilities"]:
                continue
            with self.subTest(role=definition["role_code"]):
                group_ids = [
                    self.env.ref(xmlid).id
                    for xmlid in definition["group_xmlids"]
                ]
                user = users.create({
                    "name": definition["label"],
                    "login": "menu.acl.%s" % definition["role_code"],
                    "company_id": self.company.id,
                    "company_ids": [(6, 0, self.company.ids)],
                    "groups_id": [
                        (6, 0, list(dict.fromkeys([
                            self.env.ref("base.group_user").id,
                            *group_ids,
                        ])))
                    ],
                })
                user_env = user.with_user(user).env
                visible = user_env["ir.ui.menu"]._visible_menu_ids()
                menus = user_env["ir.ui.menu"].browse(visible).filtered(
                    lambda menu: (
                        bool(menu.action)
                        and menu.get_external_id().get(menu.id)
                        in formal_menu_xmlids
                    )
                )
                action_menus = menus.filtered(
                    lambda menu: bool(
                        getattr(
                            menu.action.sudo(),
                            "groups_id",
                            self.env["res.groups"],
                        )
                    )
                )
                self.assertTrue(action_menus)
                for menu in action_menus:
                    action = menu.action.sudo()
                    self.assertTrue(
                        bool(action.groups_id & user.groups_id),
                        (definition["role_code"], menu.complete_name),
                    )
                    if action._name != "ir.actions.act_window":
                        continue
                    self.assertTrue(
                        user_env[action.res_model].check_access_rights(
                            "read",
                            raise_exception=False,
                        ),
                        (definition["role_code"], action.res_model),
                    )

    def test_business_role_form_does_not_expose_technical_groups(self):
        arch = self.env.ref(
            'smart_construction_core.view_business_role_version_form'
        ).arch_db
        self.assertIn('capability_group_line_ids', arch)
        self.assertNotIn('capability_line_ids', arch)
        self.assertNotIn('group_sc_cap_', arch)

    def test_final_runtime_contract_matches_native_group_acl_and_record_rules(self):
        from ..services import capability_registry
        from odoo.addons.smart_core.delivery.effective_delivery_service import EffectiveDeliveryService
        role = self._role()
        version = self._version(role)
        version.action_publish()
        user = self._subject()
        baseline_groups = set(user.groups_id.ids)
        baseline_read = self.env['project.project'].with_user(user).check_access_rights('read', raise_exception=False)
        assignment = self._assignment(role, user)
        assignment.action_activate()
        actor = user.with_user(user).with_context(allowed_company_ids=self.company.ids)
        if 'sc.scene.company.enablement' in self.env:
            # The composed product requires enterprise scenario activation in
            # addition to native role authority. Exercise the real intent path;
            # granting a role must not silently enable a company's business.
            self.assertIn(
                capability_registry.capability_authorization_for_user(
                    actor, 'project.list.open'
                )['reason_code'],
                {'', 'NAVIGATION_AUTHORITY_DENIED'},
            )
            from odoo.addons.smart_core.delivery.edition_release_snapshot_service import EditionReleaseSnapshotService
            from odoo.addons.smart_construction_scene.handlers.scenario_activation import ScenarioActivationSetHandler
            EditionReleaseSnapshotService(self.env).freeze_release_surface(
                product_key='construction.standard', version='synthetic-auth02-role-journey',
                note='Rolled-back role navigation fixture', replace_active=True)
            assigned_groups = set(user.groups_id.ids)
            activation = ScenarioActivationSetHandler(self.Roles.env).run(payload={
                'intent': 'scenario.activation.set', 'params': {
                    'company_id': self.company.id, 'scene_key': 'project.initiation',
                    'enablement_scope': 'business.v1', 'enabled': True}})
            self.assertTrue(activation['ok'], activation)
            self.assertEqual(set(user.groups_id.ids), assigned_groups)
        delivery = EffectiveDeliveryService(actor.env).resolve()
        verdict = capability_registry.capability_authorization_for_user(actor, 'project.list.open')
        self.assertEqual(verdict['state'], 'allow', verdict)
        action_id = self.env.ref('smart_construction_core.action_sc_project_list').id
        from odoo.addons.smart_core.delivery.runtime_route_authority import published_pairs
        pair = next(pair for pair in published_pairs(delivery.route_authority) if pair[1] == action_id)
        visible_menu_ids = set(
            actor.env["ir.ui.menu"]._visible_menu_ids()
        )
        self.assertIn(pair[0], visible_menu_ids)
        from odoo.addons.smart_core.handlers.route_authority_validate import RouteAuthorityValidateHandler
        route = {'menu_id': pair[0], 'action_id': pair[1]}
        gate = RouteAuthorityValidateHandler(actor.env, su_env=actor.env['ir.model'].sudo().env)
        self.assertTrue(gate.handle(route).ok)
        from odoo.addons.smart_core.app_config_engine.services.dispatchers.action_dispatcher import ActionDispatcher
        from odoo.addons.smart_core.core.unified_page_contract_v2_assembler import assemble_unified_page_contract_v2
        source, _versions = ActionDispatcher(actor.env, actor.env['ir.model'].sudo().env).dispatch({
            'subject': 'action', 'action_id': action_id, 'view_type': 'tree',
        })
        contract = assemble_unified_page_contract_v2(
            source, source_type='ui.contract', request_id='auth02.project.readonly',
            node_actor_env=actor.env,
        )
        self.assertEqual(contract['statusContract']['globalStatus']['pageAuth'], 'read')
        rights = contract['statusContract']['globalStatus']['effectiveRecordCapabilities']
        self.assertTrue(rights['read'])
        for operation in ('create', 'write', 'unlink'):
            self.assertFalse(rights[operation])
        for create in (row for row in contract['actionContract']['actionRuleList']
                       if row['actionId'] == 'action.list.create'):
            self.assertFalse(create['authorizationAllowed'])
            self.assertFalse(create['allowed'])
        projects = self.env['project.project'].create([
            {'name': 'Allowed project', 'company_id': self.company.id,
             'user_id': self.env.uid, 'privacy_visibility': 'followers'},
            {'name': 'Private project', 'company_id': self.company.id,
             'user_id': self.env.uid, 'privacy_visibility': 'followers'},
            {'name': 'Other company project', 'company_id': self.other.id,
             'user_id': self.env.uid, 'privacy_visibility': 'followers'},
        ])
        # Entry authority is a permission fact, not a count of accessible rows.
        # Before membership there are no visible records in this sample, yet
        # the read-authorized project entry must remain available.
        self.assertFalse(actor.env['project.project'].search([('id', 'in', projects.ids)]))
        self.assertEqual(capability_registry.capability_authorization_for_user(
            actor, 'project.list.open')['state'], 'allow')
        self.assertTrue(gate.handle(route).ok)
        self.env['sc.project.member.assignment'].create({'project_id': projects[0].id, 'user_id': user.id})
        with self.assertRaisesRegex(UserError, '项目公司'), self.env.cr.savepoint():
            self.env['sc.project.member.assignment'].create({'project_id': projects[2].id, 'user_id': user.id})
        visible = actor.env['project.project'].search([('id', 'in', projects.ids)])
        self.assertEqual(visible.ids, projects[0].ids)
        # Reading must not silently include Odoo's independent export authority.
        with self.assertRaisesRegex(UserError, '导出'):
            visible.export_data(['name'])
        export_group = self.env.ref('base.group_allow_export')
        user.write({'groups_id': [(4, export_group.id)]})
        self.assertEqual(visible.export_data(['name'])['datas'], [['Allowed project']])
        for hidden in projects[1:]:
            target = hidden.with_env(actor.env)
            with self.assertRaises(AccessError):
                target.read(['name'])
            with self.assertRaises(AccessError):
                target.export_data(['name'])
        for operation in ('write', 'create', 'unlink'):
            self.assertFalse(visible.check_access_rights(operation, raise_exception=False))
        assignment.action_revoke()
        self.assertIn(export_group, user.groups_id)
        self.assertEqual(set(user.groups_id.ids), baseline_groups | set((export_group | export_group.trans_implied_ids).ids))
        self.assertEqual(actor.env['project.project'].check_access_rights('read', raise_exception=False), baseline_read)
        verdict = capability_registry.capability_authorization_for_user(actor, 'project.list.open')
        self.assertEqual(verdict['state'], 'deny', verdict)
        remaining = EffectiveDeliveryService(actor.env).resolve()
        self.assertFalse(any(pair[1] == action_id for pair in published_pairs(remaining.route_authority)))
        self.assertFalse(gate.handle(route).ok)

    def test_source_snapshot_binds_version_and_revocation_removes_it(self):
        with self._qualified_mapping():
            role = self._role()
            version = self._version(role)
            version.action_publish()
            user = self._subject()
            assignment = self._assignment(role, user)
            assignment.action_activate()
            source = assignment._source()
            self.assertIn(':version:%s' % version.id, source)
            self.assertIn(source, user.sc_group_authority_state['sources'])
            assignment.action_revoke()
            self.assertNotIn(source, user.sc_group_authority_state['sources'])
            self.assertIn(self.env.ref('base.group_user'), user.groups_id)


    def _change(self, role, assignments, operation='migrate'):
        return self.env['sc.business.role.change'].with_user(self.admin).create({
            'name': 'Explicit user authority change', 'role_id': role.id,
            'operation': operation, 'assignment_ids': [(6, 0, assignments.ids)],
        })

    def test_native_multi_selection_splits_51_users_without_applying_authority(self):
        role = self._role()
        self._version(role).action_publish()
        users = self.env['res.users'].with_context(no_reset_password=True).create([
            {'name': 'Bulk subject %s' % i, 'login': 'auth02_bulk_%s' % i,
             'company_id': self.company.id, 'company_ids': [(6, 0, self.company.ids)],
             'groups_id': [(6, 0, self.env.ref('base.group_user').ids)]}
            for i in range(51)
        ])
        assignments = self.env['sc.user.role.assignment'].with_user(self.admin).create([
            {'role_id': role.id, 'user_id': user.id} for user in users
        ])
        action = assignments.action_activate()
        batches = self.env['sc.business.role.change'].with_user(self.admin).search(action['domain'])
        self.assertEqual(sorted(len(batch.assignment_ids) for batch in batches), [1, 50])
        self.assertEqual(set(batches.assignment_ids.ids), set(assignments.ids))
        self.assertEqual(set(batches.mapped('state')), {'draft'})
        self.assertEqual(set(assignments.mapped('state')), {'draft'})
        self.assertFalse(users.filtered(lambda user: user.has_group('smart_construction_core.group_sc_cap_project_read')))

    def _queued_grant(self):
        role = self._role()
        self._version(role).action_publish()
        assignment = self._assignment(role, self._subject())
        batch = self._change(role, assignment, 'grant')
        batch.action_preview()
        batch.action_schedule()
        return batch, assignment, batch.sudo().scheduled_job_id

    def test_native_scheduler_uses_initiator_and_is_idempotent(self):
        batch, assignment, job = self._queued_grant()
        before = deepcopy(assignment.user_id.sc_group_authority_state)
        self.assertEqual(batch.scheduled_by, self.admin)
        self.assertEqual(job.user_id, self.env.ref('base.user_root'))
        self.assertEqual(job.numbercall, 1)
        batch.action_schedule()
        self.assertEqual(batch.sudo().scheduled_job_id, job)
        self.assertEqual(assignment.user_id.sc_group_authority_state, before)
        job.method_direct_trigger()
        self.assertEqual((batch.state, assignment.state, batch.queue_state), ('done', 'active', 'dispatched'))
        self.assertEqual(batch.confirmed_by, self.admin)
        after = deepcopy(assignment.user_id.sc_group_authority_state)
        job.method_direct_trigger()
        self.assertEqual(assignment.user_id.sc_group_authority_state, after)

    def test_cancelling_queued_batch_leaves_authority_unchanged(self):
        batch, assignment, job = self._queued_grant()
        before = deepcopy(assignment.user_id.sc_group_authority_state)
        batch.action_cancel()
        job.method_direct_trigger()
        self.assertEqual((batch.state, batch.queue_state, assignment.state), ('cancelled', 'cancelled', 'draft'))
        self.assertEqual(assignment.user_id.sc_group_authority_state, before)

    def test_scheduler_cannot_retain_removed_administrator_authority(self):
        batch, assignment, job = self._queued_grant()
        self.admin.write({'groups_id': [(6, 0, self.env.ref('base.group_user').ids)]})
        job.method_direct_trigger()
        self.assertEqual(batch.sudo().state, 'failed')
        self.assertEqual(assignment.sudo().state, 'draft')
        self.assertFalse(assignment.sudo().user_id.has_group('smart_construction_core.group_sc_cap_project_read'))

    def test_scheduled_batch_uses_configured_approval_without_premature_effect(self):
        self._approval_policy()
        batch, assignment, job = self._queued_grant()
        job.method_direct_trigger()
        self.assertTrue(batch.review_ids)
        self.assertEqual((batch.state, assignment.state), ('preview', 'draft'))

    def test_stale_second_scheduled_batch_does_not_undo_first_batch(self):
        first, assignment, job = self._queued_grant()
        second_assignment = self._assignment(first.role_id, self._subject('second_scheduled'))
        second = self._change(first.role_id, second_assignment, 'grant')
        second.action_preview()
        second.action_schedule()
        extra = self.env['res.groups'].create({'name': 'Independent authority after queued preview'})
        self.assertNotIn(extra, second_assignment.user_id.groups_id)
        second_assignment.user_id.sudo().write({'groups_id': [(4, extra.id)]})
        self.assertNotEqual(second._plan(), second.sudo().preview_snapshot)
        job.method_direct_trigger()
        second.sudo().scheduled_job_id.method_direct_trigger()
        second.invalidate_recordset()
        second_assignment.invalidate_recordset()
        self.assertEqual((first.state, assignment.state), ('done', 'active'))
        self.assertEqual((second.state, second_assignment.state), ('failed', 'draft'))
        self.assertIn(extra, second_assignment.user_id.groups_id)

    def test_explicit_adjustment_changes_only_selected_users_and_is_idempotent(self):
        with self._qualified_mapping():
            role = self._role()
            v1 = self._version(role)
            v1.action_publish()
            first, second = self._subject('first'), self._subject('second')
            a1, a2 = self._assignment(role, first), self._assignment(role, second)
            a1.action_activate()
            a2.action_activate()
            before_second = deepcopy(second.sc_group_authority_state)
            v2 = self._version(role)
            v2.action_publish()
            change = self._change(role, a1)
            change.action_preview()
            self.assertEqual((change.affected_count, change.retained_count), (1, 1))
            self.assertEqual(a1.version_id, v1)
            change.action_execute()
            self.assertEqual(change.state, 'done', change.result_text)
            self.assertEqual(a1.version_id, v2)
            self.assertEqual(a2.version_id, v1)
            self.assertEqual(second.sc_group_authority_state, before_second)
            after = deepcopy(first.sc_group_authority_state)
            change.action_execute()
            self.assertEqual(first.sc_group_authority_state, after)
            self.assertEqual(change.executed_count, 1)

    def test_stale_preview_does_not_overwrite_new_native_authority(self):
        with self._qualified_mapping():
            role = self._role()
            old = self._version(role)
            old.action_publish()
            user = self._subject()
            assignment = self._assignment(role, user)
            assignment.action_activate()
            self._version(role).action_publish()
            change = self._change(role, assignment)
            change.action_preview()
            extra = self.env['res.groups'].create({'name': 'New explicit authorization'})
            user.write({'groups_id': [(4, extra.id)]})
            changed = deepcopy(user.sc_group_authority_state)
            change.action_execute()
            self.assertEqual(change.state, 'failed')
            self.assertEqual(change.executed_count, 0)
            self.assertEqual(assignment.version_id, old)
            self.assertEqual(user.sc_group_authority_state, changed)
            self.assertIn(extra, user.groups_id)

    def test_emergency_revocation_preserves_other_role_and_shows_no_false_removal(self):
        with self._qualified_mapping():
            first = self._role()
            second = self.Roles.create({'name': 'Independent role', 'code': 'independent'})
            self._version(first).action_publish()
            self._version(second).action_publish()
            user = self._subject()
            a1, a2 = self._assignment(first, user), self._assignment(second, user)
            a1.action_activate()
            a2.action_activate()
            before = set(user.groups_id.ids)
            change = self._change(first, a1, 'revoke')
            change.action_preview()
            self.assertEqual(change.sudo().preview_snapshot['users'][0]['model_permission_delta'], [])
            change.action_execute()
            self.assertEqual(change.state, 'done', change.result_text)
            self.assertEqual(a1.state, 'revoked')
            self.assertEqual(a2.state, 'active')
            self.assertEqual(set(user.groups_id.ids), before)

    def test_failure_mid_batch_rolls_back_all_users_and_bindings(self):
        with self._qualified_mapping():
            role = self._role()
            old = self._version(role)
            old.action_publish()
            first, second = self._subject('first'), self._subject('second')
            a1, a2 = self._assignment(role, first), self._assignment(role, second)
            a1.action_activate()
            a2.action_activate()
            self._version(role).action_publish()
            change = self._change(role, a1 | a2)
            change.action_preview()
            before = {u.id: deepcopy(u.sc_group_authority_state) for u in first | second}
            users_type = type(first)
            original = users_type._sc_replace_group_authority_source
            def fail_second(record, source, roots):
                if record.id == second.id:
                    raise UserError('Synthetic failure after first user')
                return original(record, source, roots)
            with patch.object(users_type, '_sc_replace_group_authority_source', fail_second):
                change.action_execute()
            self.assertEqual((change.state, change.executed_count, change.failed_count), ('failed', 0, 2))
            self.assertEqual((a1 | a2).version_id, old)
            for user in first | second:
                self.assertEqual(user.sc_group_authority_state, before[user.id])

    def test_preview_cannot_be_forged_or_edited_after_confirmation_basis_is_frozen(self):
        with self._qualified_mapping():
            role = self._role()
            self._version(role).action_publish()
            assignment = self._assignment(role, self._subject())
            assignment.action_activate()
            change = self._change(role, assignment, 'revoke')
            with self.assertRaises(AccessError):
                change.write({'state': 'done'})
            change.action_preview()
            with self.assertRaises(AccessError):
                change.write({'assignment_ids': [(5, 0, 0)]})
            with self.assertRaises(AccessError):
                change.unlink()


    def test_authority_history_preserves_business_facts_after_role_rename(self):
        with self._qualified_mapping():
            role = self._role()
            version = self._version(role)
            version.action_publish()
            event = self.env['sc.business.role.event'].search([('role_id', '=', role.id), ('action', '=', 'publish')])
            snapshot = deepcopy(event.details)
            role.write({'name': 'Different current role name'})
            self.assertEqual(event.details, snapshot)
            self.assertEqual(event.details['role_name'], 'Project observer')
            self.assertEqual(event.details['actor_name'], self.admin.name)
            self.assertEqual(
                event.details['capability_group_facts'][
                    'smart_construction_core.group_sc_cap_project_read'
                ]['label'],
                'SC 能力 - 项目中心只读',
            )
            self.assertIn('SC 能力 - 项目中心只读', event.summary)

    def test_adjustment_cannot_mix_roles_or_companies(self):
        with self._qualified_mapping():
            role = self._role()
            self._version(role).action_publish()
            assignment = self._assignment(role, self._subject())
            other = self.Roles.create({'name': 'Other role', 'code': 'other'})
            with self.assertRaises(UserError), self.env.cr.savepoint():
                self._change(other, assignment)

    def test_confirming_admin_must_be_the_previewing_admin(self):
        with self._qualified_mapping():
            role = self._role()
            self._version(role).action_publish()
            assignment = self._assignment(role, self._subject())
            assignment.action_activate()
            change = self._change(role, assignment, 'revoke')
            change.action_preview()
            before = deepcopy(assignment.user_id.sudo().sc_group_authority_state)
            with self.assertRaises(UserError):
                change.with_user(self.env.user).action_execute()
            self.assertEqual(assignment.state, 'active')
            self.assertEqual(assignment.user_id.sudo().sc_group_authority_state, before)


    def _approval_policy(self):
        group = self.env.ref('smart_construction_core.group_sc_cap_finance_manager')
        reviewer = self._subject('chosen_authority_reviewer')
        reviewer.write({'groups_id': [(4, group.id)]})
        policy = self.env['sc.approval.policy'].create({
            'name': 'User configured authority review', 'code': 'auth02_test_review',
            'target_model': 'sc.business.role.change', 'company_id': self.company.id,
            'approval_required': True, 'mode': 'single',
            'step_ids': [(0, 0, {'name': 'Enterprise chosen reviewer', 'sequence': 1, 'approval_scope_key': 'finance_manager'})],
        })
        return policy, reviewer

    def test_configured_approval_gates_grant_without_recursive_submission(self):
        with self._qualified_mapping():
            role = self._role()
            self._version(role).action_publish()
            user = self._subject()
            assignment = self._assignment(role, user)
            policy, reviewer = self._approval_policy()
            before = deepcopy(user.sc_group_authority_state)
            result = assignment.action_activate()
            batch = self.env['sc.business.role.change'].browse(result['res_id']).with_user(self.admin)
            self.assertEqual(assignment.state, 'draft')
            self.assertEqual(user.sc_group_authority_state, before)
            self.assertTrue(batch.review_ids)
            review_ids = batch.review_ids.ids
            duplicate = assignment.action_activate()
            self.assertEqual(duplicate['res_id'], batch.id)
            self.assertIn(batch.validation_status, ('waiting', 'pending'))
            with self.assertRaises(UserError):
                batch.action_execute()
            self.assertEqual(batch.review_ids.ids, review_ids)
            batch.with_user(reviewer).validate_tier()
            self.assertEqual(batch.validation_status, 'validated')
            self.assertEqual(batch.state, 'done', batch.result_text)
            self.assertEqual(assignment.state, 'active')
            self.assertTrue(batch.completed_review_text)
            batch.action_execute()
            self.assertEqual(batch.state, 'done', batch.result_text)
            self.assertEqual(assignment.state, 'active')
            self.assertEqual(batch.review_ids.ids, review_ids)
            self.assertEqual(self.env['sc.business.role.change'].search_count([('role_id', '=', role.id)]), 1)

    def test_regrant_uses_current_role_across_existing_entry_points(self):
        role = self._role()
        contract_group = 'smart_construction_core.group_sc_cap_contract_read'
        previous = self._version(role)
        previous.write({'capability_group_line_ids': [(0, 0, {'group_xmlid': contract_group})]})
        previous.action_publish()
        people = [self._subject('regrant_' + suffix) for suffix in ('record', 'wizard', 'user')]
        assignments = [self._assignment(role, person) for person in people]
        for assignment in assignments:
            assignment.action_activate()
            assignment.action_revoke()
            self.assertEqual(assignment.state, 'revoked')

        policy, reviewer = self._approval_policy()
        policy.sequence = 1
        action = assignments[0].action_activate()
        changes = self.Roles.env['sc.business.role.change']
        stale = changes.browse(action['res_id'])
        self.assertEqual(stale.target_version_id, previous)

        current = self._version(role)
        current.action_publish()
        stale.with_user(reviewer).validate_tier()
        self.assertEqual(stale.state, 'failed')
        self.assertEqual(assignments[0].state, 'revoked')
        self.assertFalse(people[0].has_group(contract_group))

        record_action = assignments[0].action_activate()
        wizard = self.Roles.env['sc.business.role.assignment.wizard'].create({
            'role_id': role.id, 'user_ids': [(6, 0, people[1].ids)],
        })
        wizard_action = wizard.action_confirm()
        self.Roles.env['sc.user.role.assignment']._sc_submit_user_role_specs(
            people[2].with_env(self.Roles.env), [{'role_ids': role.ids}],
        )
        batches = changes.browse([record_action['res_id'], wizard_action['res_id']])
        batches |= changes.search([('assignment_ids', 'in', assignments[2].ids),
                                   ('operation', '=', 'grant'), ('state', '=', 'preview')])
        self.assertEqual(len(batches), 3)
        for batch in batches:
            self.assertEqual(batch.target_version_id, current)
            self.assertEqual(batch.assignment_ids.version_id, previous)
            batch.with_user(reviewer).validate_tier()
            self.assertEqual(batch.state, 'done', batch.result_text)
            self.assertEqual(batch.assignment_ids.version_id, current)
            self.assertFalse(batch.assignment_ids.user_id.has_group(contract_group))
        for assignment in assignments:
            audit = self.env['sc.business.role.event'].search([
                ('assignment_id', '=', assignment.id), ('action', '=', 'revoke'),
            ])
            self.assertEqual(audit.version_id, previous)
        progress = role.action_open_role_changes()
        self.assertEqual(progress['res_id'], stale.id)

    def test_role_progress_keeps_migration_and_rejected_revocation(self):
        role = self._role()
        self._version(role).action_publish()
        migration = self._assignment(role, self._subject('progress_migrate'))
        revoked = self._assignment(role, self._subject('progress_revoke'))
        (migration | revoked).action_activate()
        self._version(role).action_publish()
        changes = self.Roles.env['sc.business.role.change']
        adjustment = changes.browse(migration.action_prepare_adjustment()['res_id'])
        adjustment.action_preview()
        policy, reviewer = self._approval_policy()
        policy.sequence = 1
        revocation = changes.browse(revoked.action_revoke()['res_id'])
        self.assertIn(revocation.validation_status, ('waiting', 'pending'))
        action = role.action_open_role_changes()
        self.assertEqual(changes.search(action['domain']), revocation | adjustment)

        revocation.with_user(reviewer).reject_tier()
        self.assertEqual(revocation.validation_status, 'rejected')
        self.assertEqual(revoked.state, 'active')
        self.assertEqual(changes.search(role.action_open_role_changes()['domain']), revocation | adjustment)

    def test_assignment_progress_tracks_approval_and_effect_separately(self):
        role = self._role()
        self._version(role).action_publish()
        user = self._subject('role_assignment_progress_subject')
        assignment = self._assignment(role, user)
        self._approval_policy()

        self.assertEqual(assignment.role_configuration_state, '未提交')
        batch = self.env['sc.business.role.change'].browse(
            assignment.action_activate()['res_id']
        )
        assignment.invalidate_recordset(['role_configuration_state'])
        user.invalidate_recordset([
            'sc_business_role_authorization_state',
            'sc_business_role_authorization_summary',
        ])
        self.assertEqual(assignment.state, 'draft')
        self.assertEqual(
            assignment.role_configuration_state,
            '未生效；授权审批中',
        )
        self.assertEqual(user.sc_business_role_authorization_state, 'pending')
        self.assertIn('未生效；授权审批中', user.sc_business_role_authorization_summary)

        batch.with_user(batch.review_ids.reviewer_ids[:1]).validate_tier()
        assignment.invalidate_recordset(['role_configuration_state'])
        user.invalidate_recordset([
            'sc_business_role_authorization_state',
            'sc_business_role_authorization_summary',
        ])
        self.assertEqual(assignment.state, 'active')
        self.assertEqual(assignment.role_configuration_state, '已生效')
        self.assertEqual(user.sc_business_role_authorization_state, 'active')

        revocation = self.env['sc.business.role.change'].browse(
            assignment.action_revoke()['res_id']
        )
        assignment.invalidate_recordset(['role_configuration_state'])
        user.invalidate_recordset([
            'sc_business_role_authorization_state',
            'sc_business_role_authorization_summary',
        ])
        self.assertEqual(assignment.state, 'active')
        self.assertEqual(
            assignment.role_configuration_state,
            '已生效；撤销审批中',
        )
        self.assertEqual(user.sc_business_role_authorization_state, 'pending')
        revocation.with_user(
            revocation.review_ids.reviewer_ids[:1]
        ).reject_tier()
        assignment.invalidate_recordset(['role_configuration_state'])
        user.invalidate_recordset([
            'sc_business_role_authorization_state',
            'sc_business_role_authorization_summary',
        ])
        self.assertEqual(assignment.state, 'active')
        self.assertEqual(
            assignment.role_configuration_state,
            '已生效；撤销已驳回',
        )
        self.assertEqual(user.sc_business_role_authorization_state, 'rejected')

        revocation = self.env['sc.business.role.change'].browse(
            assignment.action_revoke()['res_id']
        )
        revocation.with_user(
            revocation.review_ids.reviewer_ids[:1]
        ).validate_tier()
        assignment.invalidate_recordset(['role_configuration_state'])
        user.invalidate_recordset([
            'sc_business_role_authorization_state',
            'sc_business_role_authorization_summary',
        ])
        self.assertEqual(assignment.state, 'revoked')
        self.assertEqual(assignment.role_configuration_state, '已撤销')
        self.assertEqual(user.sc_business_role_authorization_state, 'revoked')

        regrant = self.env['sc.business.role.change'].browse(
            assignment.action_activate()['res_id']
        )
        assignment.invalidate_recordset(['role_configuration_state'])
        user.invalidate_recordset([
            'sc_business_role_authorization_state',
            'sc_business_role_authorization_summary',
        ])
        self.assertEqual(assignment.state, 'revoked')
        self.assertEqual(
            assignment.role_configuration_state,
            '已撤销；重新授权审批中',
        )
        self.assertEqual(user.sc_business_role_authorization_state, 'pending')
        regrant.with_user(regrant.review_ids.reviewer_ids[:1]).reject_tier()
        assignment.invalidate_recordset(['role_configuration_state'])
        user.invalidate_recordset([
            'sc_business_role_authorization_state',
            'sc_business_role_authorization_summary',
        ])
        self.assertEqual(assignment.state, 'revoked')
        self.assertEqual(
            assignment.role_configuration_state,
            '已撤销；重新授权已驳回',
        )
        self.assertEqual(user.sc_business_role_authorization_state, 'rejected')

    def test_ordinary_entries_block_self_assignment_while_history_remains_readable(self):
        from io import StringIO

        role = self._role()
        self._version(role).action_publish()
        Assignments = self.env['sc.user.role.assignment'].with_user(self.admin)
        with self.assertRaises(AccessError):
            Assignments.create({
                'role_id': role.id,
                'user_id': self.admin.id,
            })
        historical = self.env['sc.user.role.assignment'].create({
            'role_id': role.id,
            'user_id': self.admin.id,
        })
        with self.assertRaises(AccessError):
            historical.with_user(self.admin).action_activate()
        self.assertTrue(historical.with_user(self.admin).read(['state']))
        action = self.admin.with_user(self.admin).action_sc_manage_business_roles()
        self.assertFalse(action['context']['create'])
        other = self._subject('ordinary_assignment_target')
        other_action = other.with_user(self.admin).action_sc_manage_business_roles()
        self.assertTrue(other_action['context']['create'])
        assignment_view = etree.parse(StringIO(
            self.env.ref(
                'smart_construction_core.view_user_role_assignment_form'
            ).arch_db
        )).getroot()
        user_field = assignment_view.xpath("//field[@name='user_id']")[0]
        self.assertIn("('id', '!=', uid)", user_field.get('domain'))
        self.assertTrue(
            assignment_view.xpath(
                "//field[@name='role_configuration_state']"
            )
        )
        self.assertIn(
            '本人历史记录可查看',
            ' '.join(assignment_view.itertext()),
        )
        wizard_view = etree.parse(StringIO(
            self.env.ref(
                'smart_construction_core.view_business_role_assignment_wizard_form'
            ).arch_db
        )).getroot()
        self.assertIn(
            "('id', '!=', uid)",
            wizard_view.xpath("//field[@name='user_ids']")[0].get('domain'),
        )
        role_view = etree.parse(StringIO(
            self.env.ref(
                'smart_construction_core.view_business_role_form'
            ).arch_db
        )).getroot()
        self.assertIn(
            "('id', '!=', uid)",
            role_view.xpath("//field[@name='initial_user_ids']")[0].get('domain'),
        )

    def test_enterprise_role_and_purchase_scope_acceptance(self):

        with self.env.cr.savepoint() as fixture:
            company = self.env["res.company"].create({"name": "Enterprise role controls"})
            self.register_business_company(company, tenant_key="role-control-proof")
            root = self.env(context=dict(self.env.context, allowed_company_ids=company.ids))
            roles = root["sc.business.role"]
            roles.import_product_default_roles(company_ids=company.ids, role_codes=["executive"])
            internal = root.ref("base.group_user")
            config_admin = root.ref("smart_construction_core.group_sc_cap_business_config_admin")
            Users = root["res.users"].with_context(no_reset_password=True)
            actor, selected, unchanged = Users.create([
                {"name": login, "login": login, "company_id": company.id,
                 "company_ids": [(6, 0, company.ids)],
                 "groups_id": [(6, 0, (internal | config_admin).ids if admin else internal.ids)]}
                for login, admin in (("role-control-admin", True), ("role-control-selected", False),
                                     ("role-control-unchanged", False))
            ])
            role = roles.with_user(actor).search([
                ("company_id", "=", company.id), ("code", "=", "executive"),
            ])
            original = role.current_version_id
            assignments = root["sc.user.role.assignment"].with_user(actor).create([
                {"role_id": role.id, "user_id": user.id} for user in selected | unchanged
            ])
            assignments.action_activate()
            role.action_new_version()
            role.write({"draft_capability_group_line_ids": [(5, 0, 0)]})
            action = role.action_review_draft()
            change = root[action["res_model"]].with_user(actor).browse(action["res_id"])
            change.write({"publication_scope": "selected",
                          "assignment_ids": [(6, 0, assignments.filtered(lambda a: a.user_id == selected).ids)]})
            change.action_preview()
            self.assertEqual(role.current_version_id, original)
            self.assertEqual(assignments.version_id, original)
            change.action_execute()
            self.assertEqual(change.state, "done", change.result_text)
            self.assertNotEqual(role.current_version_id, original)
            self.assertEqual(role.current_version_id.sudo().base_group_xmlids, ["base.group_user"])
            for model in ("construction.contract", "payment.request", "purchase.order"):
                self.assertFalse(root[model].with_user(selected).check_access_rights("read", False))
                self.assertTrue(root[model].with_user(unchanged).check_access_rights("read", False))
            role_view = root.ref("smart_construction_core.view_business_role_form")
            role_form_fields = build_native_onchange_spec(
                roles.with_user(actor), view_id=role_view.id,
            )
            for field_name in ("initial_capability_group_ids", "initial_user_ids"):
                self.assertEqual(role_form_fields[field_name]["fields"], {"display_name": {}})
            buyer_role = roles.with_user(actor).create({
                "name": "Purchase order reader", "company_id": company.id,
                "draft_company_scope_mode": "role_company",
                "draft_operation_strategy_scope": "direct",
                "initial_capability_group_ids": [(6, 0, root.ref(
                    "smart_construction_core.group_sc_cap_purchase_read",
                ).ids)],
                "initial_user_ids": [(6, 0, selected.ids)],
            })
            self.assertTrue(buyer_role.code.startswith("role_"))
            self.assertEqual(buyer_role.current_version_id.company_scope_mode, "role_company")
            self.assertEqual(buyer_role.current_version_id.operation_strategy_scope, "direct")
            self.assertEqual(buyer_role.assignment_ids.user_id, selected)
            self.assertEqual(buyer_role.assignment_ids.state, "active")
            Orders = root["purchase.order"]
            order = Orders.create({
                "partner_id": company.partner_id.id, "company_id": company.id,
                "order_line": [(0, 0, {"display_type": "line_note", "name": "Role proof", "product_qty": 0.0})],
            })
            other_company = self.env["res.company"].create({"name": "Other purchase tenant"})
            other_order = Orders.with_company(other_company).create({
                "partner_id": other_company.partner_id.id, "company_id": other_company.id,
                "order_line": [(0, 0, {"display_type": "line_note", "name": "Other tenant", "product_qty": 0.0})],
            })
            for own, foreign in ((order, other_order), (order.order_line, other_order.order_line)):
                scoped = own.with_user(selected)
                self.assertEqual(scoped.read(["name"])[0]["id"], own.id)
                for operation in ("write", "create", "unlink"):
                    self.assertFalse(scoped.check_access_rights(operation, False))
                with self.assertRaises(AccessError):
                    foreign.with_env(scoped.env).read(["name"])
            fixture.rollback()

    def test_single_save_creates_role_and_requests_initial_user_approval(self):
        person = self._subject('single_save_initial_user')
        policy, reviewer = self._approval_policy()
        policy.sequence = 1
        created = self.Roles.create({
            'name': 'Single-save purchasing role',
            'company_id': self.company.id,
            'draft_company_scope_mode': 'role_company',
            'draft_operation_strategy_scope': 'joint',
            'initial_capability_group_ids': [(6, 0, self.env.ref(
                'smart_construction_core.group_sc_cap_purchase_read',
            ).ids)],
            'initial_user_ids': [(6, 0, person.ids)],
        })
        self.assertTrue(created.code.startswith('role_'))
        self.assertEqual(created.current_version_id.company_scope_mode, 'role_company')
        self.assertEqual(created.current_version_id.operation_strategy_scope, 'joint')
        self.assertEqual(created.assignment_ids.user_id, person)
        self.assertEqual(created.assignment_ids.state, 'draft')
        self.assertFalse(person.has_group('smart_construction_core.group_sc_cap_purchase_read'))
        action = created.action_open_role_changes()
        batch = self.env[action['res_model']].browse(action['res_id'])
        self.assertIn(batch.validation_status, ('waiting', 'pending'))
        self.assertIn('等待审批人办理', batch.next_step_text)
        from odoo.addons.smart_core.core.contract_version_negotiation import WEB_CLIENT_CONTRACT_CAPABILITIES
        from odoo.addons.smart_core.handlers.execute_button import ExecuteButtonHandler
        from odoo.addons.smart_core.handlers.ui_contract_v2 import UiContractV2Handler
        from ..services.review_work_item_service import CurrentWorkItemService

        reviewer_env = self.env(user=reviewer, context={**self.env.context, 'allowed_company_ids': self.company.ids})
        self.assertFalse(reviewer_env[batch._name].check_access_rights('write', False))
        workspace = CurrentWorkItemService(reviewer_env).build()
        todo = next(section for section in workspace['sections'] if section['key'] == 'todo')
        item = next(row for row in todo['items'] if row['key'] == f'{batch._name}:{batch.id}')
        origin = item['target']['work_item_origin']
        request = {
            'op': 'model', 'model': batch._name, 'record_id': batch.id,
            'view_type': 'form', 'render_profile': 'readonly', 'work_item_origin': origin,
            'delivery_profile': 'full', 'client_type': 'web_pc', 'accepted_contract_versions': ['2.7.x'],
            'client_contract_capabilities': list(WEB_CLIENT_CONTRACT_CAPABILITIES),
        }
        result = UiContractV2Handler(reviewer_env, su_env=self.env).handle(request)
        self.assertTrue(result.ok, result.to_legacy_dict())
        self.assertEqual(result.data['dataContract']['mainData']['id'], batch.id)

        non_reviewer = UiContractV2Handler(self.Roles.env, su_env=self.env).handle(request)
        self.assertFalse(non_reviewer.ok)
        self.assertFalse(item['actions'])
        action = next(rule for rule in result.data['actionContract']['actionRuleList']
                      if rule.get('button', {}).get('name') == 'validate_tier')
        self.assertTrue(action['allowed'] and action['enabled'])
        payload = {
            'params': {'model': batch._name, 'res_id': batch.id, 'button': {
                'type': 'object', 'name': 'validate_tier', 'action_id': action['actionId'],
                'backend_identity': action['backendIdentity'], 'source_widget_id': action['sourceWidgetId'],
            }},
            'meta': {'work_item_origin': origin},
        }
        approval = ExecuteButtonHandler(reviewer_env, payload=payload).handle()
        self.assertTrue(approval.get('ok'), approval)
        self.assertFalse(ExecuteButtonHandler(reviewer_env, payload=payload).handle().get('ok'))
        self.assertEqual(created.assignment_ids.state, 'active')
        self.assertFalse(batch.next_step_text)
        self.assertTrue(person.has_group('smart_construction_core.group_sc_cap_purchase_read'))

    def _enable_multi_company_role_scope(self):
        plan = self.env['sc.subscription.plan'].create({
            'name': 'Role scope preview plan',
            'code': 'role_scope_preview',
            'multi_company_enabled': True,
        })
        self.env['sc.subscription'].create({
            'company_id': self.company.id,
            'plan_id': plan.id,
            'state': 'active',
        })

    def test_sensitive_contract_fields_follow_the_granting_role_scope(self):
        from ..models.support import business_role

        self._enable_multi_company_role_scope()
        companies = self.company | self.other
        self.admin.write({'company_ids': [(4, self.other.id)]})
        user = self._subject('split_contract_amount_scope')
        user.write({'company_ids': [(4, self.other.id)]})
        catalog = deepcopy(load_product_default_roles(self.env))
        settings = {
            'operation_manager': (self.company, 'direct'),
            'finance_user': (self.other, 'joint'),
        }
        for definition in catalog['roles']:
            if definition['role_code'] in settings:
                definition['company_scope_mode'] = 'role_company'
                definition['operation_strategy_scope'] = settings[definition['role_code']][1]
        Roles = self.Roles.with_context(allowed_company_ids=companies.ids)
        with patch.object(business_role, 'load_product_default_roles', return_value=catalog):
            for code, (company, _strategy) in settings.items():
                self.env['sc.business.role'].import_product_default_roles(company_ids=company.ids, role_codes=[code])
                role = Roles.search([('code', '=', code), ('company_id', '=', company.id)])
                assignment = Roles.env['sc.user.role.assignment'].create({'role_id': role.id, 'user_id': user.id})
                assignment.action_activate()
                self.assertEqual(assignment.state, 'active')

        partner = self.env['res.partner'].create({'name': 'Contract amount scope counterparty'})
        contracts = self.env['construction.contract']
        for sequence, (company, strategy) in enumerate(settings.values(), start=1):
            admin_env = self.env(context={**self.env.context, 'allowed_company_ids': company.ids})
            project = admin_env['project.project'].create({
                'name': 'Scoped amount project %s' % sequence,
                'company_id': company.id,
                'operation_strategy': strategy,
            })
            project.message_subscribe(partner_ids=user.partner_id.ids)
            contract = admin_env['construction.contract'].create({
                'type': 'in', 'subject': 'Scoped amount contract %s' % sequence,
                'project_id': project.id, 'company_id': company.id, 'partner_id': partner.id,
            })
            admin_env['construction.contract.line'].create({
                'contract_id': contract.id, 'qty_contract': 1.0, 'price_contract': sequence * 100.0,
            })
            contracts |= contract

        caller = contracts.with_user(user).with_context(allowed_company_ids=companies.ids)
        self.assertFalse(caller.env.su)
        domain = [('id', 'in', contracts.ids)]
        rows = {row['id']: row for row in caller.search_read(domain, ['subject', 'amount_total', 'cash_balance'])}
        self.assertEqual(set(rows), set(contracts.ids))
        operating, funding = contracts
        self.assertGreater(operating.amount_total, 0.0)
        self.assertGreater(funding.cash_balance, 0.0)
        self.assertEqual(rows[operating.id]['amount_total'], operating.amount_total)
        self.assertIsNone(rows[operating.id]['cash_balance'])
        self.assertIsNone(rows[funding.id]['amount_total'])
        self.assertEqual(rows[funding.id]['cash_balance'], funding.cash_balance)
        self.assertEqual(
            caller.read_group(domain, ['amount_total:sum'], [], lazy=False)[0]['amount_total'],
            operating.amount_total,
        )
        self.assertEqual(
            caller.search(domain + [('amount_total', '>', 0)], order='amount_total').ids,
            operating.ids,
        )

    def test_native_finance_account_creates_single_and_mixed_amount_batch(self):
        user = self._subject('native_finance_scope_creation')
        user.write({'groups_id': [
            (4, self.env.ref('smart_construction_core.group_sc_cap_finance_manager').id),
            (4, self.env.ref('smart_construction_core.group_sc_cap_project_funding_read').id),
        ]})
        self.assertFalse(user._sc_has_enforced_role_scope())
        fixture = self.env(context={**self.env.context, 'allowed_company_ids': self.company.ids})
        project = fixture['project.project'].create({
            'name': 'Native finance amount creation',
            'company_id': self.company.id,
        })
        project.message_subscribe(partner_ids=user.partner_id.ids)
        partner = fixture['res.partner'].create({'name': 'Native finance counterparty'})
        executions = fixture['sc.payment.execution'].with_user(user)
        self.assertFalse(executions.env.su)
        self.assertTrue(executions.check_access_rights('create', raise_exception=False))
        base = {'project_id': project.id, 'partner_id': partner.id, 'source_kind': 'actual_outflow'}
        single = executions.create({**base, 'name': 'Native single amount', 'paid_amount': 37.0})
        mixed = executions.create([
            {**base, 'name': 'Native batch with amount', 'paid_amount': 83.0},
            {**base, 'name': 'Native batch without amount'},
        ])
        self.assertEqual(single.paid_amount, 37.0)
        self.assertEqual(mixed.mapped('paid_amount'), [83.0, 0.0])

    def test_finance_detail_obeys_payment_request_scope(self):
        from ..models.support import business_role

        user = self._subject('finance_detail_parent_scope')
        user.write({'groups_id': [(4, self.env.ref('base.group_allow_export').id)]})
        catalog = deepcopy(load_product_default_roles(self.env))
        definition = next(row for row in catalog['roles'] if row['role_code'] == 'finance_user')
        definition.update(company_scope_mode='role_company', operation_strategy_scope='direct')
        with patch.object(business_role, 'load_product_default_roles', return_value=catalog):
            self.env['sc.business.role'].import_product_default_roles(
                company_ids=self.company.ids, role_codes=['finance_user'],
            )
        role = self.Roles.search([('company_id', '=', self.company.id), ('code', '=', 'finance_user')])
        assignment = self.Roles.env['sc.user.role.assignment'].create({'role_id': role.id, 'user_id': user.id})
        assignment.action_activate()
        self.assertEqual(assignment.state, 'active')
        context = dict(self.env.context, allowed_company_ids=self.company.ids)
        fixture = self.env(context=context)
        partner = fixture['res.partner'].create({'name': 'Finance detail scope counterparty'})
        lines = fixture['payment.request.line']
        for strategy in ('direct', 'joint'):
            project = fixture['project.project'].create({
                'name': 'Finance detail scope ' + strategy, 'company_id': self.company.id,
                'operation_strategy': strategy,
            })
            project.message_subscribe(partner_ids=user.partner_id.ids)
            request = fixture['payment.request'].create({
                'type': 'pay', 'project_id': project.id, 'partner_id': partner.id, 'amount': 41.0,
            })
            lines |= fixture['payment.request.line'].create({
                'request_id': request.id, 'legacy_line_id': strategy, 'legacy_parent_id': 'finance-detail',
                'amount': 41.0, 'current_pay_amount': 41.0,
            })
        allowed, denied = lines.with_user(user)
        self.assertFalse(allowed.env.su)
        self.assertEqual(allowed.request_id.read(['name'])[0]['id'], allowed.request_id.id)
        with self.assertRaises(AccessError):
            denied.request_id.read(['name'])
        with self.assertRaises(AccessError):
            denied.read(['amount'])
        with self.assertRaises(AccessError):
            denied.export_data(['amount'])
        with self.assertRaises(AccessError):
            denied.export_data(['.id'])
        domain = [('id', 'in', lines.ids)]
        self.assertEqual(allowed.search(domain).ids, allowed.ids)
        self.assertEqual(allowed.read_group(domain, ['amount:sum'], [], lazy=False)[0]['amount'], 41.0)

    def test_company_level_contract_scope_is_previewed_and_read_back(self):
        self._enable_multi_company_role_scope()
        user = self._subject('company_level_contract_scope_subject')
        user.write({'company_ids': [(4, self.other.id)]})
        self.env['sc.business.role'].import_product_default_roles(
            company_ids=self.company.ids, role_codes=['business_config_admin'],
        )
        config_role = self.Roles.search([('code', '=', 'business_config_admin'), ('company_id', '=', self.company.id)])
        self._assignment(config_role, user).action_activate()
        manager = 'smart_construction_core.group_sc_cap_general_contract_manager'
        role = self.Roles.create({'name': 'Direct contract manager', 'code': 'company_contract_direct'})
        joint_role = self.Roles.create({'name': 'Joint contract manager', 'code': 'company_contract_joint'})
        for managed_role, strategy in ((role, 'direct'), (joint_role, 'joint')):
            version = self._version(managed_role)
            version.write({
                'company_scope_mode': 'role_company',
                'operation_strategy_scope': strategy,
                'capability_group_line_ids': [(5, 0, 0), (0, 0, {'group_xmlid': manager})],
            })
            version.action_publish()
        assignment = self._assignment(role, user)
        assignment.action_activate()
        joint_assignment = self._assignment(joint_role, user)
        joint_assignment.action_activate()
        self.assertEqual(assignment.state, 'active')

        model = self.env['sc.general.contract']
        contracts = model.create([{
            'contract_name': 'Company-level contract ' + company.name,
            'company_id': company.id,
            'partner_id': company.partner_id.id,
            'contract_direction': 'neutral',
            'amount_total': 100,
        } for company in self.company | self.other])
        caller = model.with_user(user).with_context(allowed_company_ids=(self.company | self.other).ids)
        domain = [('id', 'in', contracts.ids)]
        self.assertFalse(caller.search(domain))
        before = user._sc_business_role_effective_scope()
        self.assertEqual(before['company_operation_strategies'], {str(self.company.id): ['direct', 'joint']})
        expected = [
            [model._name, mode, self.company.id, 'company_without_project']
            for mode in ('create', 'read', 'unlink', 'write')
        ]

        for strategy, key, opposite in (
            ('all', 'model_operation_scopes_added', 'model_operation_scopes_removed'),
            ('direct', 'model_operation_scopes_removed', 'model_operation_scopes_added'),
        ):
            role.action_new_version()
            version = role.draft_version_id
            version.write({'operation_strategy_scope': strategy})
            action = role.action_review_draft()
            change = self.Roles.env[action['res_model']].browse(action['res_id'])
            if strategy == 'all':
                with self.assertRaisesRegex(AccessError, '角色调整会使本人获得新增权限或数据范围'):
                    change.with_user(user).action_preview()
            change.action_preview()
            row = change.sudo().preview_snapshot['users'][0]
            self.assertEqual(row['data_scope_delta'][key], expected)
            self.assertFalse(row['data_scope_delta'][opposite])
            self.assertEqual(row['before_data_scope']['company_operation_strategies'],
                             row['after_data_scope']['company_operation_strategies'])
            self.assertIn('无项目的公司级记录', change.impact_text)
            change.action_execute()
            self.assertEqual(change.state, 'done', change.result_text)
            self.assertEqual(assignment.version_id, version)
            self.assertEqual(user._sc_business_role_effective_scope(),
                             change.sudo().execution_snapshot['users'][0]['after_data_scope'])
            self.assertIn('其中 1 人的数据范围发生变化', change.result_text)
            self.assertEqual(caller.search(domain).ids, contracts[:1].ids if strategy == 'all' else [])

    def test_assignment_selection_search_matches_person_within_target_role(self):
        role = self._role()
        other_role = self.Roles.create({'name': 'Other role', 'code': 'other_role', 'company_id': self.company.id})
        chosen = self._subject('role_recipient_target')
        unselected = self._subject('different_role_recipient')
        target = self._assignment(role, chosen)
        self._assignment(role, unselected)
        self._assignment(other_role, chosen)
        Assignments = self.Roles.env['sc.user.role.assignment']
        term = chosen.name
        search = ApiDataHandler(Assignments.env)._build_search_term_domain(Assignments, term, ['id'])
        self.assertEqual(Assignments.search([('role_id', '=', role.id)] + search).ids, target.ids)
        self.assertEqual(target.with_env(Assignments.env).display_name, term)

    def test_first_default_role_edit_previews_only_actual_scope_changes(self):
        self._enable_multi_company_role_scope()
        self.env['sc.business.role'].import_product_default_roles(
            company_ids=self.company.ids, role_codes=['executive'],
        )
        role = self.Roles.search([('company_id', '=', self.company.id), ('code', '=', 'executive')])
        user = self._subject('role_first_scope_edit')
        user.write({'company_ids': [(4, self.other.id)]})
        assignment = self._assignment(role, user)
        assignment.action_activate()
        original = assignment.version_id
        baseline = user._sc_business_role_effective_scope()
        self.assertIn(self.other.id, baseline['company_ids'])
        self.assertIn('joint', baseline['operation_strategies'])

        # A historical default role can carry a handling label for a native
        # capability already present in its frozen group facts.
        snapshot = deepcopy(original.sudo().authority_snapshot)
        snapshot['handling_capability_facts']['fixture.contract.lookup'] = {'label': '示例合同查询'}
        odoo_models.Model.write(original.sudo(), {'authority_snapshot': snapshot})

        role.action_new_version()
        draft = role.draft_version_id
        draft.write({'company_scope_mode': 'role_company', 'operation_strategy_scope': 'direct'})
        drafted = draft._resolve_authority()
        self.assertEqual(set(drafted['capability_group_xmlids']), set(snapshot['capability_group_xmlids']))
        self.assertFalse(drafted['handling_capability_facts'])
        policy, reviewer = self._approval_policy()
        policy.sequence = 1
        action = role.action_review_draft()
        batch = self.Roles.env[action['res_model']].browse(action['res_id'])
        self.assertIn('角色职责移除：无', batch.impact_text)
        self.assertNotIn('示例合同查询', batch.impact_text)
        batch.action_preview()
        preview = batch.impact_text
        self.assertEqual(preview.count('角色职责新增：无'), 2)
        self.assertEqual(preview.count('角色职责移除：无'), 2)
        self.assertNotIn('示例合同查询', preview)
        self.assertIn('公司数据范围移除：' + self.other.name, preview)
        self.assertIn('经营方式范围移除：仅联营项目', preview)
        batch.action_execute()
        self.assertEqual(batch.with_user(reviewer).read(['impact_text'])[0]['impact_text'], preview)
        self.assertEqual(user._sc_business_role_effective_scope(), baseline)

        batch.with_user(reviewer).validate_tier()
        self.assertEqual(batch.state, 'done', batch.result_text)
        self.assertEqual(assignment.version_id, draft)
        self.assertTrue(user.has_group('smart_construction_core.group_sc_cap_contract_read'))
        effective = user._sc_business_role_effective_scope()
        self.assertEqual(effective['company_ids'], self.company.ids)
        self.assertEqual(effective['operation_strategies'], ['direct'])
        self.assertEqual(effective, batch.sudo().execution_snapshot['users'][0]['after_data_scope'])
        self.assertEqual(batch.impact_text, preview)
        self.assertIn('其中 1 人的数据范围发生变化', batch.result_text)
        self.assertNotIn('公司、项目范围保持不变', batch.result_text)

    def test_new_role_rights_can_apply_only_to_future_users_after_approval(self):
        self._enable_multi_company_role_scope()
        role = self._role()
        previous = self._version(role)
        previous.write({'company_scope_mode': 'authorized_companies'})
        previous.action_publish()
        user = self._subject('role_future_scope_existing')
        user.write({'company_ids': [(4, self.other.id)]})
        assignment = self._assignment(role, user)
        assignment.action_activate()
        role.action_new_version()
        draft = role.draft_version_id
        draft.write({
            'company_scope_mode': 'role_company',
            'operation_strategy_scope': 'direct',
            'capability_group_line_ids': [(5, 0, 0), (0, 0, {
                'group_xmlid': 'smart_construction_core.group_sc_cap_finance_read',
            })],
        })
        policy, reviewer = self._approval_policy()
        policy.sequence = 1
        action = role.action_review_draft()
        batch = self.env[action['res_model']].with_user(self.admin).browse(action['res_id'])
        batch.action_preview()
        self.assertIn('公司数据范围移除：' + self.other.name, batch.impact_text)
        self.assertIn('经营方式范围移除：仅联营项目', batch.impact_text)
        batch.action_cancel()

        action = role.action_review_draft()
        batch = self.env[action['res_model']].with_user(self.admin).browse(action['res_id'])
        batch.write({'publication_scope': 'future'})
        batch.action_preview()
        self.assertFalse(batch.assignment_ids)
        self.assertEqual(batch.affected_count, 0)
        self.assertIn('生效范围：仅以后新增人员', batch.impact_text)
        self.assertIn('受影响的现有人员：0 人', batch.impact_text)
        self.assertIn('移除：其他已授权公司', batch.impact_text)
        self.assertIn('移除：联营项目', batch.impact_text)
        for label in (
            previous.sudo().authority_snapshot['capability_group_facts']['smart_construction_core.group_sc_cap_project_read']['label'],
            draft._resolve_authority()['capability_group_facts']['smart_construction_core.group_sc_cap_finance_read']['label'],
        ):
            self.assertIn(label, batch.impact_text)
        preview = batch.impact_text
        batch.action_execute()
        self.assertIn(batch.validation_status, ('waiting', 'pending'))
        self.assertEqual(batch.with_user(reviewer).read(['impact_text'])[0]['impact_text'], preview)
        self.assertEqual(role.current_version_id, previous)
        self.assertEqual(assignment.version_id, previous)
        batch.with_user(reviewer).validate_tier()
        self.assertEqual(batch.state, 'done', batch.result_text)
        self.assertEqual(role.current_version_id, draft)
        self.assertEqual(assignment.version_id, previous)
        finance_group = 'smart_construction_core.group_sc_cap_finance_read'
        self.assertFalse(user.has_group(finance_group))
        next_assignment = self._assignment(role, self._subject('role_future_scope_new'))
        self.assertEqual(next_assignment.version_id, draft)

    def test_pending_review_cannot_be_bypassed_by_disabling_policy(self):
        with self._qualified_mapping():
            role = self._role()
            self._version(role).action_publish()
            assignment = self._assignment(role, self._subject())
            policy, reviewer = self._approval_policy()
            result = assignment.action_activate()
            batch = self.env['sc.business.role.change'].browse(result['res_id']).with_user(self.admin)
            policy.write({'approval_required': False})
            with self.assertRaises(UserError):
                batch.action_execute()
            self.assertEqual(assignment.state, 'draft')
            self.assertTrue(batch.review_ids)

    def test_enabled_but_empty_approval_rule_does_not_fall_back_to_direct_effect(self):
        with self._qualified_mapping():
            role = self._role()
            self._version(role).action_publish()
            assignment = self._assignment(role, self._subject())
            policy, reviewer = self._approval_policy()
            policy.step_ids.write({'active': False})
            policy.step_ids.unlink()
            with self.assertRaises(UserError), self.env.cr.savepoint():
                assignment.action_activate()
            self.assertEqual(assignment.state, 'draft')

    def test_default_approval_path_applies_once_without_review_recursion(self):
        with self._qualified_mapping():
            role = self._role()
            self._version(role).action_publish()
            user = self._subject()
            assignment = self._assignment(role, user)
            before_epoch = user.token_version
            result = assignment.action_activate()
            batch = self.env['sc.business.role.change'].browse(result['res_id'])
            self.assertEqual(batch.state, 'done', batch.result_text)
            self.assertFalse(batch.review_ids)
            self.assertGreater(user.token_version, before_epoch)
            self.assertEqual(self.env['sc.business.role.change'].search_count([('role_id', '=', role.id)]), 1)
            after = user.token_version
            assignment.action_activate()
            self.assertEqual(user.token_version, after)

    def test_activation_returns_the_formal_role_change_action(self):
        with self._qualified_mapping():
            role = self._role()
            self._version(role).action_publish()
            assignment = self._assignment(role, self._subject())

            result = assignment.action_activate()
            batch = self.env['sc.business.role.change'].browse(result['res_id'])
            action = self.env.ref(
                'smart_construction_core.action_business_role_change'
            )
            form_view = self.env.ref(
                'smart_construction_core.view_business_role_change_form'
            )

            self.assertEqual(result['id'], action.id)
            self.assertEqual(result['res_model'], batch._name)
            self.assertEqual(result['res_id'], batch.id)
            self.assertEqual(result['view_mode'], 'form')
            self.assertEqual(result['views'], [(form_view.id, 'form')])
            self.assertEqual(batch.state, 'done', batch.result_text)


    def test_cancel_pending_approval_leaves_all_effective_authority_unchanged(self):
        with self._qualified_mapping():
            role = self._role()
            self._version(role).action_publish()
            user = self._subject()
            assignment = self._assignment(role, user)
            policy, reviewer = self._approval_policy()
            before = (deepcopy(user.sc_group_authority_state), set(user.groups_id.ids), user.token_version, assignment.version_id.id)
            result = assignment.action_activate()
            batch = self.env['sc.business.role.change'].browse(result['res_id']).with_user(self.admin)
            review_ids = batch.review_ids.ids
            self.assertTrue(review_ids)
            batch.action_cancel()
            self.assertEqual(batch.state, 'cancelled')
            self.assertFalse(batch.review_ids)
            self.assertEqual([row['id'] for row in batch.sudo().cancelled_review_snapshot], review_ids)
            self.assertTrue(batch.cancelled_review_text)
            self.assertEqual(batch.cancelled_by, self.admin)
            self.assertEqual((user.sc_group_authority_state, set(user.groups_id.ids), user.token_version, assignment.version_id.id), before)
            self.assertEqual(assignment.state, 'draft')
            with self.assertRaises(UserError):
                batch.action_execute()
            batch.action_cancel()
            self.assertEqual(user.token_version, before[2])

    def test_effective_authority_cannot_be_cancelled_as_pending(self):
        with self._qualified_mapping():
            role = self._role()
            self._version(role).action_publish()
            user = self._subject()
            assignment = self._assignment(role, user)
            result = assignment.action_activate()
            batch = self.env['sc.business.role.change'].browse(result['res_id']).with_user(self.admin)
            before = deepcopy(user.sc_group_authority_state)
            with self.assertRaises(UserError):
                batch.action_cancel()
            self.assertEqual(assignment.state, 'active')
            self.assertEqual(user.sc_group_authority_state, before)

    def test_context_defaults_cannot_forge_authorization_state(self):
        role = self._role()
        subject = self._subject('context_default_assignment_subject')
        with self.assertRaises(AccessError):
            self.env['sc.business.role.version'].with_user(self.admin).with_context(default_state='published').create({'role_id': role.id})
        with self.assertRaises(AccessError):
            self.env['sc.business.role.change'].with_user(self.admin).with_context(default_state='done').create({'name': 'Forged', 'role_id': role.id})
        with self.assertRaises(AccessError):
            self.env['sc.user.role.assignment'].with_user(self.admin).with_context(default_state='active').create({'role_id': role.id, 'user_id': subject.id})


    def test_removing_effective_role_is_a_new_setting_and_preserves_prior_fact(self):
        with self._qualified_mapping():
            role = self._role()
            self._version(role).action_publish()
            user = self._subject()
            assignment = self._assignment(role, user)
            first = assignment.action_activate()
            grant = self.env['sc.business.role.change'].browse(first['res_id'])
            grant_facts = deepcopy(grant.preview_snapshot)
            second = assignment.action_revoke()
            removal = self.env['sc.business.role.change'].browse(second['res_id'])
            self.assertNotEqual(grant, removal)
            self.assertEqual((grant.state, removal.state), ('done', 'done'))
            self.assertEqual(grant.preview_snapshot, grant_facts)
            self.assertEqual(removal.operation, 'revoke')
            self.assertEqual(assignment.state, 'revoked')


    def test_project_read_binding_has_real_read_access_without_price_write_expansion(self):
        with self._qualified_mapping():
            role = self._role()
            self._version(role).action_publish()
            user = self._subject()
            self._assignment(role, user).action_activate()
            project = self.env['project.project'].create({
                'name': 'Authorized project information', 'company_id': self.company.id,
                'user_id': self.env.uid, 'privacy_visibility': 'followers',
            })
            self.env['sc.project.member.assignment'].create({'project_id': project.id, 'user_id': user.id})
            target = project.with_user(user).with_context(allowed_company_ids=self.company.ids)
            self.assertEqual(target.read(['name'])[0]['name'], project.name)
            with self.assertRaises(AccessError):
                target.write({'name': 'Unauthorized change'})
            for model in ('sc.labor.price', 'sc.equipment.price', 'sc.subcontract.price', 'sc.equipment.plan'):
                records = self.env[model].with_user(user)
                for operation in ('create', 'write', 'unlink'):
                    self.assertFalse(records.check_access_rights(operation, raise_exception=False), (model, operation))

    def test_native_list_buttons_reach_contract_with_explicit_multi_selection(self):
        view = self.env.ref('smart_construction_core.view_user_role_assignment_tree')
        projection = self.env['app.view.config'].with_user(self.admin).with_context(
            contract_view_id=view.id, contract_projection_readonly=True,
        )._generate_from_fields_view_get('sc.user.role.assignment', 'tree')
        actions = {row['name']: row for row in projection.arch_parsed.get('header_buttons', [])}
        for name in ('action_activate', 'action_revoke', 'action_prepare_adjustment'):
            self.assertIn(name, actions)
            self.assertEqual(actions[name]['level'], 'toolbar')
            self.assertEqual(actions[name]['execution_scope'], 'recordset')
            self.assertEqual(actions[name]['selection'], 'multi')
            self.assertEqual(actions[name]['payload']['method'], name)
        batch_view = self.env.ref('smart_construction_core.view_business_role_change_tree')
        projection = self.env['app.view.config'].with_user(self.admin).with_context(
            contract_view_id=batch_view.id, contract_projection_readonly=True,
        )._generate_from_fields_view_get('sc.business.role.change', 'tree')
        actions = {row['name']: row for row in projection.arch_parsed.get('header_buttons', [])}
        for name in ('action_preview', 'action_schedule'):
            self.assertEqual(actions[name]['level'], 'toolbar')
            self.assertEqual(actions[name]['execution_scope'], 'recordset')
            self.assertEqual(actions[name]['selection'], 'multi')
            self.assertEqual(actions[name]['payload']['method'], name)

    def test_collection_intent_executes_selected_assignments_through_fresh_contract(self):
        from odoo.addons.smart_core.handlers.execute_button import ExecuteButtonHandler
        role = self._role()
        self._version(role).action_publish()
        assignments = self._assignment(role, self._subject('intent_subject_a')) | self._assignment(role, self._subject('intent_subject_b'))
        action = self.env.ref('smart_construction_core.action_user_role_assignment')
        menu = self.env.ref('smart_construction_core.menu_user_role_assignment')
        scene_key = self._entry_scene_key(menu)
        handler = ExecuteButtonHandler(env=assignments.env, su_env=self.env, context={
            'allowed_company_ids': self.company.ids,
        }, payload={'params': {}, 'meta': {
            'action_id': action.id, 'menu_id': menu.id, 'scene_key': scene_key,
        }})
        contract = handler._load_current_action_contract(model=assignments._name,
            record_id=assignments[0].id, action_id=action.id, menu_id=menu.id,
            view_type='tree', scene_key=scene_key)
        rules = [row for row in contract['actionContract']['actionRuleList']
                 if row.get('button', {}).get('name') == 'action_activate']
        self.assertEqual(len(rules), 1)
        rule = rules[0]
        self.assertEqual(rule['executionScope'], 'recordset')
        result = ExecuteButtonHandler(env=assignments.env, su_env=self.env, context={
            'allowed_company_ids': self.company.ids,
        }, payload={'params': {'model': assignments._name, 'res_id': assignments.ids,
            'button': {'name': 'action_activate', 'type': 'object', 'execution_scope': 'recordset',
                       'action_id': rule['actionId'], 'backend_identity': rule['backendIdentity'],
                       'source_widget_id': rule['sourceWidgetId']}},
            'meta': {'action_id': action.id, 'menu_id': menu.id, 'scene_key': scene_key}}).handle()
        self.assertTrue(result['ok'], result)
        assignments.invalidate_recordset()
        self.assertEqual(set(assignments.mapped('state')), {'active'})

    def test_native_import_intent_previews_and_creates_draft_assignments(self):
        import base64
        from odoo.addons.smart_core.handlers.api_data_import import ApiDataImportHandler
        role = self._role()
        self._version(role).action_publish()
        users = self._subject('import_intent_a') | self._subject('import_intent_b')
        Assignments = self.env['sc.user.role.assignment'].with_user(self.admin)
        csv = 'role_id/.id,user_id/.id,note\n' + ''.join(
            '%s,%s,Imported draft\n' % (role.id, user.id) for user in users)
        params = {'model': Assignments._name, 'file_name': 'role_assignments.csv',
                  'file_type': 'text/csv', 'file': base64.b64encode(csv.encode()).decode(),
                  'fields': ['role_id/.id', 'user_id/.id', 'note'],
                  'columns': ['role_id/.id', 'user_id/.id', 'note'], 'has_headers': True}
        # Separate pre-existing account facts from the native import savepoint,
        # as they are at the real HTTP request boundary (no test commit).
        self.env.flush_all()
        before = {user.id: deepcopy(user.sc_group_authority_state) for user in users}
        for phase in ('describe', 'inspect', 'validate', 'execute'):
            result = ApiDataImportHandler(env=Assignments.env, su_env=self.env,
                context={'allowed_company_ids': self.company.ids},
                payload={'params': dict(params, phase=phase)}).handle()
            self.assertTrue(result['ok'], result)
            if phase in ('validate', 'execute'):
                self.assertTrue(result['data']['valid'], result['data']['messages'])
            records = Assignments.search([('role_id', '=', role.id)])
            self.assertEqual(len(records), 2 if phase == 'execute' else 0)
        self.assertEqual(set(records.mapped('state')), {'draft'})
        self.assertEqual(set(records.user_id.ids), set(users.ids))
        for user in users:
            user.invalidate_recordset()
            self.assertEqual(user.sc_group_authority_state, before[user.id])
            self.assertFalse(user.has_group('smart_construction_core.group_sc_cap_project_read'))

    def test_native_import_intent_rejects_authority_and_company_injection(self):
        import base64
        from odoo.addons.smart_core.handlers.api_data_import import ApiDataImportHandler
        self.env.flush_all()
        for field, value in (('state', 'published'), ('company_id/.id', str(self.other.id))):
            with self.subTest(field=field):
                code = 'import_injection_' + field.split('/')[0]
                columns = ['name', 'code', field]
                content = ','.join(columns) + '\nInjected,' + code + ',' + value + '\n'
                result = ApiDataImportHandler(env=self.Roles.env, su_env=self.env,
                    context={'allowed_company_ids': self.company.ids}, payload={'params': {
                        'model': self.Roles._name, 'phase': 'execute', 'file_name': 'invalid_roles.csv',
                        'file_type': 'text/csv', 'file': base64.b64encode(content.encode()).decode(),
                        'fields': columns, 'columns': columns, 'has_headers': True,
                    }}).handle()
                self.assertFalse(result.get('ok') and result.get('data', {}).get('valid'), result)
                self.assertFalse(self.env['sc.business.role'].search([('code', '=', code)]))

    def test_empty_assignment_list_declares_native_import_capability(self):
        from odoo.addons.smart_core.handlers.execute_button import ExecuteButtonHandler
        action = self.env.ref('smart_construction_core.action_user_role_assignment')
        menu = self.env.ref('smart_construction_core.menu_user_role_assignment')
        scene_key = self._entry_scene_key(menu)
        handler = ExecuteButtonHandler(env=self.Roles.env, su_env=self.env,
            context={'allowed_company_ids': self.company.ids}, payload={'params': {}})
        contract = handler._load_current_action_contract(model='sc.user.role.assignment',
            record_id=0, action_id=action.id, menu_id=menu.id, view_type='tree',
            scene_key=scene_key)
        policies = contract['actionContract']['surfacePolicies']
        declarations = policies['collection_capabilities']['actions']
        imports = [row for row in declarations if row.get('action') == 'import']
        self.assertEqual(len(imports), 1, policies)
        self.assertEqual(imports[0]['scope'], 'collection')
        self.assertEqual(imports[0]['intent'], 'api.data.import')
        self.assertIs(imports[0]['available'], True)
        self.assertNotIn('import', policies['batch_policy']['available_actions'])
        self.assertFalse(self.env['sc.user.role.assignment'].search([]))

    def test_role_initialization_entries_are_visible_and_keep_native_action_identity(self):
        from odoo.addons.smart_core.handlers.execute_button import ExecuteButtonHandler
        from odoo.addons.smart_core.delivery.native_config_menu_projection import native_config_delivery_groups
        actor = self.Roles.env
        menus = [self.env.ref('smart_construction_core.' + name) for name in (
            'menu_business_role', 'menu_user_role_assignment', 'menu_business_role_change', 'menu_business_role_event')]
        visible = actor['ir.ui.menu']._visible_menu_ids()
        self.assertTrue(all(menu.id in visible for menu in menus))
        projected = {row['menu_xmlid'] for group in native_config_delivery_groups(actor) for row in group['menus']}
        self.assertTrue({menu.get_external_id()[menu.id] for menu in menus}.issubset(projected))
        init = self.env.ref('smart_construction_core.menu_sc_enterprise_initialization')
        contract = ExecuteButtonHandler(env=actor, su_env=self.env,
            context={'allowed_company_ids': self.company.ids}, payload={'params': {}})._load_current_action_contract(
                model='res.company', record_id=self.company.id, action_id=init.action.id, menu_id=init.id,
                scene_key=self._entry_scene_key(init))
        buttons = {str(row.get('button', {}).get('name')) for row in contract['actionContract']['actionRuleList']}
        self.assertTrue({str(menu.action.id) for menu in menus}.issubset(buttons), buttons)

    def test_initialization_scene_projects_all_native_entries_in_handling_order(self):
        from odoo.addons.smart_core.core.native_handling_entry_catalog import project_native_handling_catalog
        scene = {'code': 'enterprise.setup', 'extensions': {'native_handling_entry_source': {
            'view_xmlid': 'smart_construction_core.view_sc_enterprise_initialization_form'}}}
        catalog = project_native_handling_catalog(self.Roles.env, scene)
        view = self.Roles.env.ref(scene['extensions']['native_handling_entry_source']['view_xmlid'])
        declared_groups = [node for node in view._get_combined_arch().iter('group')
                           if node.findall('button')]
        navigation_methods = getattr(
            self.Roles.env[view.model],
            "_sc_readonly_navigation_button_methods",
            (),
        )
        expected = []
        for node in declared_groups:
            declared_ids = []
            for button in node.findall('button'):
                if button.get('type') == 'action':
                    declared_ids.append(int(button.get('name')))
                elif (
                    button.get('type') == 'object'
                    and button.get('name') in navigation_methods
                ):
                    resolved = getattr(
                        self.Roles.env.company,
                        button.get('name'),
                    )()
                    declared_ids.append(int(resolved['id']))
            if declared_ids:
                expected.append((node.get('name'), declared_ids))
        self.assertTrue(expected, 'the initialization source must declare actual handling entries')
        self.assertEqual(catalog['item_count'], sum(len(ids) for _, ids in expected))
        self.assertEqual(catalog['group_count'], len(expected))
        actual = [(group['key'], [self.env.ref(item['action_xmlid']).id
                   for item in group['items']]) for group in catalog['groups']]
        self.assertEqual(actual, expected, 'projection must preserve every declared action and its order')
        flat_ids = [action_id for _, ids in actual for action_id in ids]
        self.assertEqual(len(flat_ids), len(set(flat_ids)), 'duplicate handling entries are invalid')
        self.assertNotIn(
            'action_sc_document_layout',
            {
                item['action_xmlid']
                for group in catalog['groups']
                for item in group['items']
            },
            'a native dialog object button is not a navigation entry',
        )
        for group in catalog['groups']:
            for item in group['items']:
                self.assertEqual(item['target']['action_xmlid'], item['action_xmlid'])
                self.assertEqual(self.env.ref(item['action_xmlid']).res_model, item['model'])

    def test_complete_configuration_scene_keeps_native_menu_and_read_authority(self):
        from ..services.product_menu_source import load_source
        from odoo.addons.smart_core.delivery.native_config_menu_projection import native_config_delivery_groups
        actor = self.Roles.env
        visible = actor['ir.ui.menu']._visible_menu_ids()
        projected = {row['menu_xmlid'] for group in native_config_delivery_groups(actor) for row in group['menus']}
        pages = [page for row in load_source()['scenario_definitions'] for page in row['pages']]
        self.assertTrue(pages, "installed configuration entry coverage must be nonempty")
        for page in pages:
            with self.subTest(menu=page['menu_xmlid']):
                menu = actor.ref(page['menu_xmlid'])
                self.assertIn(menu.id, visible)
                self.assertIn(page['menu_xmlid'], projected)
                action = menu.action.sudo()
                self.assertEqual(action.type, 'ir.actions.act_window')
                self.assertTrue(actor[action.res_model].check_access_rights('read', raise_exception=False))
