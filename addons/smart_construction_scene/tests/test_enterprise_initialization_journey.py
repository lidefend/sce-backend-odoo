"""Real company initialization, including Scene-owned activation authority."""
from ast import literal_eval
from unittest.mock import patch

from odoo.tests.common import tagged
from odoo.exceptions import AccessError, UserError
from odoo.addons.smart_construction_core.tests.business_case import BusinessTransactionCase


@tagged("post_install", "-at_install", "enterprise_initialization_journey")
class TestEnterpriseInitializationJourney(BusinessTransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env["ir.config_parameter"].sudo().set_param(
            "sc.core.extension_modules", "smart_construction_core,smart_construction_scene"
        )
        cls.env.user.write({'company_ids': [(4, cls.env.company.id)]})
        cls.internal = cls.env.ref('base.group_user')
        cls.manager = cls.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'Synthetic role maintainer', 'login': 'auth01_role_maintainer',
            'company_id': cls.env.company.id, 'company_ids': [(6, 0, cls.env.company.ids)],
            'groups_id': [(6, 0, (cls.internal | cls.env.ref('smart_construction_core.group_sc_cap_business_config_admin')).ids)],
        })
        cls.job_a = cls.env['hr.job'].create({'name': 'Synthetic position A', 'company_id': cls.env.company.id})
        cls.job_b = cls.env['hr.job'].create({'name': 'Synthetic position B', 'company_id': cls.env.company.id})

    def _group(self, suffix):
        return self.env.ref('smart_construction_core.group_sc_role_' + suffix)

    def _subject(self, suffix, extra=None):
        group = self._group(suffix)
        self.assertTrue(group.sc_assignable_user_permission)
        groups = self.internal | group
        if extra:
            groups |= self._group(extra)
        return self.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'Synthetic separation ' + suffix, 'login': 'auth01_separation_' + suffix,
            'company_id': self.env.company.id, 'company_ids': [(6, 0, self.env.company.ids)],
            'groups_id': [(6, 0, groups.ids)],
        })

    def _managed(self, user):
        return user.with_user(self.manager).with_context(sc_runtime_user_management=True)

    def test_scene_configuration_native_permissions(self):
        model = self.env['sc.scene.company.enablement'].with_user(self.manager)
        for operation in ('read', 'create', 'write'):
            self.assertTrue(model.check_access_rights(operation, raise_exception=False))
        self.assertFalse(self.manager.has_group('base.group_system'))

    def test_enterprise_scenario_enablement_is_a_native_configuration_fact(self):
        action = self.env.ref('smart_construction_scene.action_sc_enterprise_scenario_activation')
        self.assertEqual(action._name, 'ir.actions.act_window')
        self.assertEqual(action.res_model, 'sc.product.scenario')
        published_menu = self.env.ref(
            'smart_construction_core.menu_sc_product_scenario_business_config'
        )
        self.assertTrue(published_menu.active)
        self.assertEqual(
            published_menu.action,
            self.env.ref(
                'smart_construction_core.action_sc_product_scenario_business_scope'
            ),
        )
        self.assertFalse(
            self.env.ref(
                'smart_construction_scene.menu_sc_enterprise_business_scope'
            ).active,
            "the scene-owned historical menu must not duplicate the published entry",
        )
        scenario_model = self.env[action.res_model]
        configured_scenarios = scenario_model.search(literal_eval(action.domain))
        self.assertTrue(configured_scenarios)
        self.assertTrue(all(row.enablement_scope in (False, "", "business.v1") for row in configured_scenarios))
        setup = scenario_model.search([('code', '=', 'config.enterprise_initialization')], limit=1)
        self.assertTrue(setup)
        self.assertNotIn(setup, configured_scenarios)
        with self.assertRaises(UserError):
            setup.with_user(self.manager).action_disable_for_company()
        self.assertNotIn(
            'smart_construction_core.action_sc_product_scenario',
            str(action.view_id.arch),
        )
        combined = self.env.ref(
            'smart_construction_core.view_sc_enterprise_initialization_form'
        )._get_combined_arch()
        group = combined.find(".//group[@name='enterprise_scenario_configuration']")
        self.assertIsNone(
            group,
            "enterprise settings must not compose business-scene maintenance",
        )
        from odoo.addons.smart_core.delivery.edition_release_snapshot_service import EditionReleaseSnapshotService

        self.env["ir.config_parameter"].sudo().set_param("smart_core.platform_release_db", self.env.cr.dbname)
        EditionReleaseSnapshotService(self.env).freeze_release_surface(
            product_key="construction.standard", version="native-company-scenario-test", replace_active=True,
        )
        scenario = configured_scenarios.filtered("sc_product_released")[:1]
        self.assertTrue(scenario)
        manager_scenario = scenario.with_user(self.manager)
        self.assertTrue(manager_scenario.sc_company_enabled)
        self.assertEqual(manager_scenario.sc_company_status_label, '默认启用')
        service = (
            'odoo.addons.smart_construction_scene.models.'
            'product_scenario_activation.resolve_product_released'
        )
        with patch(service, return_value=True):
            self.assertEqual(manager_scenario.action_enable_for_company(), {
                'type': 'ir.actions.client',
                'tag': 'reload',
            })
            self.assertTrue(manager_scenario.sc_company_enabled)
            self.assertEqual(manager_scenario.sc_company_status_label, '企业已启用')
            self.assertEqual(manager_scenario.action_disable_for_company(), {
                'type': 'ir.actions.client',
                'tag': 'reload',
            })
            self.assertFalse(manager_scenario.sc_company_enabled)
            self.assertEqual(manager_scenario.sc_company_status_label, '企业已停用')
        with patch(service, return_value=False), self.assertRaises(UserError):
            manager_scenario.action_enable_for_company()
        ordinary = self.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'Synthetic scenario reader',
            'login': 'synthetic_scenario_reader',
            'company_id': self.env.company.id,
            'company_ids': [(6, 0, self.env.company.ids)],
            'groups_id': [(6, 0, (self.internal | self._group('general_user')).ids)],
        })
        with patch(service, return_value=True), self.assertRaises(AccessError):
            scenario.with_user(ordinary).action_enable_for_company()

    def test_published_business_scope_menu_reaches_scene_enablement_store(self):
        import secrets

        from odoo.addons.smart_core.delivery.edition_release_snapshot_service import (
            EditionReleaseSnapshotService,
        )
        from odoo.addons.smart_core.delivery.runtime_route_authority import (
            iter_published_entries,
            menu_publication_decision,
            published_route_authority,
        )
        from odoo.addons.smart_core.security.intent_authorization import (
            authorize_intent,
        )
        from odoo.addons.smart_construction_scene.handlers.scenario_activation import (
            ScenarioActivationCatalogGetHandler,
            ScenarioActivationSetHandler,
        )
        from odoo.addons.smart_construction_scene.services.business_scene_enablement import (
            BUSINESS_SCOPE,
            business_key,
        )
        from odoo.addons.smart_construction_scene.services.tenant_scene_activation import (
            enablement_param_key,
            read_tenant_enablement,
        )

        company = self.env.company
        self.env["ir.config_parameter"].sudo().set_param(
            "smart_core.platform_release_db",
            self.env.cr.dbname,
        )
        EditionReleaseSnapshotService(self.env).freeze_release_surface(
            product_key="construction.standard",
            version="published-business-scope-entry-journey",
            note="Rolled-back business-scope entry journey evidence",
            replace_active=True,
        )
        actor = (
            self.env["res.company"]
            .with_user(self.manager)
            .with_context(allowed_company_ids=company.ids)
            .env
        )
        menu = self.env.ref(
            "smart_construction_core.menu_sc_product_scenario_business_config"
        )
        definition_action = self.env.ref(
            "smart_construction_core.action_sc_product_scenario"
        )
        legacy_menu = self.env.ref(
            "smart_construction_scene.menu_sc_enterprise_business_scope"
        )
        visible_menu_ids = actor["ir.ui.menu"]._visible_menu_ids()

        self.assertIn(menu.id, visible_menu_ids)
        self.assertNotIn(legacy_menu.id, visible_menu_ids)
        self.assertEqual(menu.action, self.env.ref(
            "smart_construction_core.action_sc_product_scenario_business_scope"
        ))
        self.assertNotEqual(menu.action, definition_action)

        route_authority = published_route_authority(actor)
        projected_rows = [
            row
            for row in iter_published_entries(route_authority)
            if row.get("menu_id") == menu.id
            and row.get("action_id") == menu.action.id
        ]
        self.assertEqual(len(projected_rows), 1)
        target = projected_rows[0]["entry_target"]
        self.assertEqual(target["type"], "admin_surface")
        self.assertEqual(target["surface"], "enterprise_business_scope")
        self.assertEqual(
            target["route"],
            "/admin/enterprise-initialization/business-scope",
        )
        self.assertTrue(
            menu_publication_decision(
                route_authority,
                menu.id,
                menu.action.id,
            )
        )

        catalog_handler = ScenarioActivationCatalogGetHandler(actor)
        catalog = catalog_handler.run(payload={
            "intent": "scenario.activation.catalog.get",
            "params": {"company_id": company.id},
        })
        self.assertTrue(catalog["ok"], catalog)
        scenario = next(
            row
            for row in catalog["data"]["business_scenarios"]
            if row["product_released"]
        )
        original = bool(scenario["configured_enabled"])
        requested = not original
        self.assertTrue(
            authorize_intent(actor, "scenario.activation.set", {})["allowed"]
        )
        handler = ScenarioActivationSetHandler(actor)
        saved = handler.run(payload={
            "intent": "scenario.activation.set",
            "params": {
                "company_id": company.id,
                "scene_key": scenario["scene_key"],
                "enablement_scope": BUSINESS_SCOPE,
                "enabled": requested,
            },
        })
        self.assertTrue(saved["ok"], saved)
        stored_key = business_key(scenario["scene_key"])
        self.assertEqual(
            read_tenant_enablement(actor, company.id, stored_key),
            requested,
        )
        stored_value = actor["ir.config_parameter"].sudo().get_param(
            enablement_param_key(company.id, stored_key)
        )
        self.assertEqual(stored_value, "1" if requested else "0")
        self.assertEqual(
            saved["data"]["catalog_readback"]["configured_enabled"],
            requested,
        )

        restored = handler.run(payload={
            "intent": "scenario.activation.set",
            "params": {
                "company_id": company.id,
                "scene_key": scenario["scene_key"],
                "enablement_scope": BUSINESS_SCOPE,
                "enabled": original,
            },
        })
        self.assertTrue(restored["ok"], restored)
        self.assertEqual(
            read_tenant_enablement(actor, company.id, stored_key),
            original,
        )

        definition = actor["sc.product.scenario"].search(
            [("code", "=", scenario["scene_key"])],
            limit=1,
        )
        self.assertTrue(definition)
        with self.assertRaises(AccessError):
            definition.write({"name": "Synthetic unauthorized product definition"})

        business_config_group = self.env.ref(
            "smart_construction_core.group_sc_cap_business_config_admin"
        )
        revoked_user = actor["res.users"].with_context(
            no_reset_password=True,
            sc_runtime_user_management=True,
        ).create({
            "name": "Synthetic revoked business config administrator",
            "login": "synthetic_revoked_business_scope_admin",
            "password": secrets.token_urlsafe(24),
            "company_id": company.id,
            "company_ids": [(6, 0, company.ids)],
        })
        self.env["res.users"].sudo().browse(revoked_user.id).write({
            "groups_id": [(4, business_config_group.id)],
        })
        revoked_user.invalidate_recordset(["groups_id"])
        self.env.registry.clear_cache()
        revoked_actor = (
            actor["res.company"]
            .with_user(revoked_user)
            .with_context(allowed_company_ids=company.ids)
            .env
        )
        self.assertTrue(
            authorize_intent(
                revoked_actor,
                "scenario.activation.set",
                {},
            )["allowed"]
        )
        self.env["res.users"].sudo().browse(revoked_user.id).write({
            "groups_id": [(3, business_config_group.id)],
        })
        revoked_user.invalidate_recordset(["groups_id"])
        self.env.registry.clear_cache()
        revoked_actor = (
            actor["res.company"]
            .with_user(revoked_user)
            .with_context(allowed_company_ids=company.ids)
            .env
        )
        with self.assertRaises(AccessError):
            authorize_intent(
                revoked_actor,
                "scenario.activation.set",
                {},
            )
        self.assertNotIn(
            menu.id,
            revoked_actor["ir.ui.menu"]._visible_menu_ids(),
        )
        with self.assertRaises(AccessError):
            definition.with_user(revoked_user).action_disable_for_company()

    def test_enterprise_initialization_configuration_journey(self):
        import secrets
        from odoo.addons.smart_construction_core.handlers.enterprise_initialization import (
            EnterpriseInitializationDomainGetHandler,
        )
        from odoo.addons.smart_construction_scene.handlers.scenario_activation import (
            ScenarioActivationCatalogGetHandler,
            ScenarioActivationSetHandler,
            ScenarioCenterActivationSetHandler,
        )
        company = self.env.company
        self.env["ir.config_parameter"].sudo().set_param("smart_core.platform_release_db", self.env.cr.dbname)
        self.env["project.project"].create({"name": "Synthetic initialization project", "company_id": company.id})
        actor = self.env['res.company'].with_user(self.manager).with_context(allowed_company_ids=company.ids).env
        from odoo.addons.smart_core.delivery.native_config_menu_projection import native_config_delivery_groups
        menu_xmlid = 'smart_construction_core.menu_sc_enterprise_initialization'
        menu = self.env.ref(menu_xmlid)
        self.assertIn(menu.id, actor['ir.ui.menu']._visible_menu_ids())
        projected = [row for group in native_config_delivery_groups(actor) for row in group['menus']
                     if row['menu_xmlid'] == menu_xmlid]
        self.assertEqual(len(projected), 1)
        target = projected[0]['entry_target']
        self.assertEqual(target['type'], 'scene')
        self.assertEqual(
            target['scene_key'],
            'entry.smart_construction_core.'
            'menu_sc_enterprise_initialization',
        )
        self.assertEqual(
            target['route'],
            '/s/entry.smart_construction_core.'
            'menu_sc_enterprise_initialization',
        )
        self.assertEqual(target['compatibility_refs']['action_id'], menu.action.id)
        self.assertEqual(target['compatibility_refs']['menu_id'], menu.id)
        from odoo.addons.smart_core.delivery.runtime_route_authority import published_route_authority, menu_publication_decision
        self.assertTrue(menu_publication_decision(published_route_authority(actor), menu.id, menu.action.id))
        ordinary_actor = actor(user=self._subject('general_user').id)
        self.assertNotIn(menu.id, ordinary_actor['ir.ui.menu']._visible_menu_ids())
        diagnose = EnterpriseInitializationDomainGetHandler(actor)

        def domain(domain_id):
            result = diagnose.run(payload={
                'intent': 'enterprise.initialization.domain.get',
                'params': {'domain_id': domain_id},
            })
            self.assertTrue(result['ok'], result)
            self.assertEqual(
                result['data']['contract_version'],
                'enterprise_initialization.v1',
            )
            self.assertEqual(
                result['data']['company']['id'],
                company.id,
            )
            self.assertEqual(result['data']['domain']['domain_id'], domain_id)
            return result['data']

        def facts(domain_id):
            return {
                row['fact_id']: row
                for row in domain(domain_id)['facts']
            }

        company_actions = {
            action['target']['action_xmlid']: action
            for action in domain('D-01')['actions']
        }
        company_action = company_actions[
            'smart_construction_core.action_sc_enterprise_company'
        ]
        self.assertEqual(
            company_action['target']['entry_target']['type'],
            'scene',
        )
        self.assertEqual(
            company_action['target']['entry_target']['scene_key'],
            'entry.smart_construction_core.action_sc_enterprise_company',
        )

        before_personnel = facts('D-04')
        before_department_count = facts('D-02')['departments']['observed']
        before_job_count = facts('D-03')['jobs']['observed']
        department = actor['hr.department'].create({'name': 'Synthetic initialization department', 'company_id': company.id})
        job = actor['hr.job'].create({'name': 'Synthetic initialization position', 'company_id': company.id})
        user = actor['res.users'].with_context(sc_runtime_user_management=True, no_reset_password=True).create({
            'name': 'Synthetic initialization employee', 'login': 'initialization_journey_employee',
            'password': secrets.token_urlsafe(24),
            'company_id': company.id, 'company_ids': [(6, 0, company.ids)],
            'sc_personnel_department_id': department.id, 'sc_personnel_job_id': job.id,
        })
        self.assertEqual(user.employee_id.department_id, department)
        self.assertEqual(user.employee_id.job_id, job)
        self.assertFalse(self._group('general_user') in user.groups_id)
        user.write({'groups_id': [(4, self._group('general_user').id)]})
        self.assertNotIn(
            self._group('general_user'),
            user.groups_id,
            'direct group writes must not bypass enterprise role assignment',
        )
        self.assertEqual(user.employee_id.job_id, job)
        after_personnel = facts('D-04')
        self.assertEqual(
            facts('D-02')['departments']['observed'],
            before_department_count + 1,
        )
        self.assertEqual(
            facts('D-03')['jobs']['observed'],
            before_job_count + 1,
        )
        for fact_id in (
            'employees',
            'internal_users',
            'employee_user_link',
            'employee_org_position',
        ):
            self.assertEqual(
                after_personnel[fact_id]['observed'],
                before_personnel[fact_id]['observed'] + 1,
            )
        self.assertEqual(
            after_personnel['employee_user_link']['action_key'],
            'personnel.record',
        )
        role_actions = {
            row['target']['action_xmlid']: row
            for row in domain('D-05')['actions']
        }
        self.assertNotIn(
            'smart_construction_core.action_business_role',
            role_actions,
            'enterprise settings must not absorb business-role management',
        )
        self.assertNotIn(
            'smart_construction_core.action_user_role_assignment',
            role_actions,
            'enterprise settings must not absorb role assignment',
        )
        ScenarioEntry = self.env['sc.product.scenario.entry'].sudo()
        for menu_xmlid, scenario_code in (
            (
                'smart_construction_core.menu_sc_runtime_user_management',
                'config.enterprise_initialization',
            ),
            (
                'smart_construction_core.menu_business_role',
                'config.enterprise_access',
            ),
            (
                'smart_construction_core.menu_user_role_assignment',
                'config.enterprise_access',
            ),
        ):
            menu = self.env.ref(menu_xmlid)
            entry = ScenarioEntry.search([('menu_id', '=', menu.id)], limit=1)
            self.assertTrue(entry, menu_xmlid)
            self.assertEqual(entry.scenario_id.code, scenario_code, menu_xmlid)
        self.env['sc.scene.company.enablement'].create({'company_id': company.id, 'scene_key': 'enterprise.setup', 'enabled': True})
        self.assertEqual(
            facts('D-12')['company_enabled_scenes']['observed'],
            0,
        )
        from odoo.addons.smart_core.delivery.edition_release_snapshot_service import EditionReleaseSnapshotService
        EditionReleaseSnapshotService(self.env).freeze_release_surface(
            product_key="construction.standard", version="synthetic-initialization-journey",
            note="Rolled-back initialization journey fixture", replace_active=True,
        )
        from odoo.addons.smart_construction_scene.services.business_scene_enablement import business_key
        from odoo.addons.smart_construction_scene.services.tenant_scene_activation import write_tenant_enablement
        from odoo.addons.smart_construction_core.services.scenario_surface_projection import load_runtime_surface

        all_scenes = load_runtime_surface(self.env)["scenarios"]
        initial_center_catalog = ScenarioActivationCatalogGetHandler(actor).run(payload={
            'intent': 'scenario.activation.catalog.get',
            'params': {'company_id': company.id},
        })['data']
        self.assertFalse(
            initial_center_catalog['center_activation']['selection_confirmed'],
        )
        self.assertEqual(
            facts('D-12')['company_enabled_scenes']['state'],
            'satisfied',
            "product-default scenes must be effective before any explicit confirmation",
        )
        for scene in all_scenes:
            write_tenant_enablement(self.env, company.id, business_key(scene["key"]), False)
        activation = ScenarioActivationSetHandler(actor)
        from odoo.addons.smart_core.security.intent_authorization import authorize_intent
        self.assertTrue(authorize_intent(actor, 'scenario.activation.set', {})['allowed'])
        with self.assertRaises(AccessError):
            authorize_intent(actor(user=user.id), 'scenario.activation.set', {})
        params = {'company_id': company.id, 'scene_key': 'project.planning', 'enablement_scope': 'business.v1'}
        self.assertTrue(activation.run(payload={'intent': 'scenario.activation.set', 'params': {**params, 'enabled': True}})['ok'])
        self.assertEqual(
            facts('D-12')['company_enabled_scenes']['observed'],
            1,
        )
        self.assertEqual(
            facts('D-12')['company_enabled_scenes']['state'],
            'satisfied',
        )
        project_member_scopes = facts('D-11')['project_member_scopes']
        self.assertEqual(project_member_scopes['state'], 'missing')
        self.assertEqual(
            project_member_scopes['action_key'],
            'project.member.permission',
        )
        self.assertIn(
            '业务配置管理员',
            project_member_scopes['requirement'],
        )
        project_issue_actions = {
            action['target']['action_xmlid']
            for issue in domain('D-11')['issues']
            for action in issue.get('actions') or []
        }
        self.assertNotIn(
            'smart_construction_core.action_sc_product_data_permission_v1',
            project_issue_actions,
            'data scope management belongs to enterprise access',
        )
        data_permission_entry = ScenarioEntry.search([
            (
                'menu_id',
                '=',
                self.env.ref(
                    'smart_construction_core.menu_sc_product_data_permission_v1'
                ).id,
            ),
        ], limit=1)
        self.assertTrue(data_permission_entry)
        self.assertEqual(
            data_permission_entry.scenario_id.code,
            'config.enterprise_access',
        )
        self.assertTrue(activation.run(payload={'intent': 'scenario.activation.set', 'params': {**params, 'enabled': False}})['ok'])
        self.assertEqual(
            facts('D-11')['project_member_scopes']['state'],
            'not_applicable',
        )
        self.assertEqual(
            facts('D-12')['company_enabled_scenes']['observed'],
            0,
        )
        self.assertEqual(
            facts('D-12')['company_enabled_scenes']['state'],
            'missing',
        )

        center_activation = ScenarioCenterActivationSetHandler(actor)
        invalid_center_result = center_activation.run(payload={
            'intent': 'scenario.activation.centers.set',
            'params': {
                'company_id': company.id,
                'update_mode': 'bulk',
                'center_keys': ['construction.center.unknown'],
            },
        })
        self.assertFalse(invalid_center_result['ok'])
        self.assertEqual(invalid_center_result['error']['code'], 400)
        self.assertEqual(
            invalid_center_result['error']['details'],
            ['construction.center.unknown'],
        )
        self.assertEqual(
            facts('D-12')['company_enabled_scenes']['observed'],
            0,
        )
        from odoo.addons.smart_construction_core.services.scenario_surface_projection import runtime_menu_scope
        workbench_scene_keys = {
            placement["scenario_key"]
            for location in runtime_menu_scope(self.env)[0].values()
            for placement in (
                location.get("scenario_locations")
                if isinstance(location.get("scenario_locations"), list)
                else []
            )
            if placement.get("center_key") == "workspace.home.workbench"
        }
        self.assertEqual(workbench_scene_keys, {
            'my_approval.workspace', 'reporting.project_portfolio', 'work.my_queue', 'workspace.home',
        })
        for scene in all_scenes:
            if scene.get("key") in workbench_scene_keys:
                write_tenant_enablement(self.env, company.id, business_key(scene["key"]), True)
        center_result = center_activation.run(payload={
            'intent': 'scenario.activation.centers.set',
            'params': {
                'company_id': company.id,
                'update_mode': 'bulk',
                'center_keys': ['workspace.home.workbench'],
            },
        })
        self.assertTrue(center_result['ok'], center_result)
        center_data = center_result['data']
        self.assertEqual(center_data['contract_version'], 'scenario_center_activation.v3')
        self.assertEqual(center_data['center_keys'], ['workspace.home.workbench'])
        self.assertEqual(
            center_data['scene_keys'],
            sorted(workbench_scene_keys),
        )
        self.assertEqual(center_data['enabled_scene_count'], len(workbench_scene_keys))
        self.assertTrue(center_data['readback']['write_committed'])
        self.assertFalse(center_data['readback']['access_granted'])
        self.assertEqual(
            facts('D-12')['company_enabled_scenes']['observed'],
            len(workbench_scene_keys),
        )
        center_catalog = ScenarioActivationCatalogGetHandler(actor).run(payload={
            'intent': 'scenario.activation.catalog.get',
            'params': {'company_id': company.id},
        })['data']
        self.assertTrue(
            center_catalog['center_activation']['apply_label'].strip(),
        )
        self.assertTrue(
            center_catalog['center_activation']['description'].strip(),
        )
        self.assertTrue(
            center_catalog['center_activation']['selection_confirmed'],
        )
        runtime_index = runtime_menu_scope(actor)[0]
        protected = [
            (key, placement["scenario_key"])
            for key, location in runtime_index.items()
            if location.get("direct_platform_exempt")
            for placement in location.get("scenario_locations") or []
        ]
        configured_rows = {row["scene_key"]: row for row in center_catalog["business_scenarios"]}
        protected = [(key, scene) for key, scene in protected if scene in configured_rows]
        self.assertTrue(protected)
        for menu_xmlid, scene_key in protected:
            self.assertIn(menu_xmlid, [
                menu["menu_xmlid"]
                for placement in configured_rows[scene_key]["placements"]
                for menu in placement["menus"]
            ])
        menu_xmlid, scene_key = next(
            (menu_xmlid, scene_key)
            for menu_xmlid, scene_key in protected
            if any(
                placement["center_key"] == "workspace.home.workbench"
                and any(
                    menu["menu_xmlid"] == menu_xmlid
                    for menu in placement["menus"]
                )
                for placement in configured_rows[scene_key]["placements"]
            )
        )
        disabled = activation.run(payload={'intent': 'scenario.activation.set', 'params': {
            'company_id': company.id, 'scene_key': scene_key, 'enablement_scope': 'business.menu.v1',
            'menu_xmlid': menu_xmlid, 'enabled': False,
        }})
        self.assertTrue(disabled['ok'], disabled)
        self.assertFalse(disabled['data']['catalog_readback']['configured_enabled'])
        self.assertFalse(disabled['data']['catalog_readback']['effective_enabled'])
        enabled_again = activation.run(payload={'intent': 'scenario.activation.set', 'params': {
            'company_id': company.id, 'scene_key': scene_key, 'enablement_scope': 'business.menu.v1',
            'menu_xmlid': menu_xmlid, 'enabled': True,
        }})
        self.assertTrue(enabled_again['ok'], enabled_again)
        self.assertTrue(enabled_again['data']['catalog_readback']['configured_enabled'])
        self.assertTrue(enabled_again['data']['catalog_readback']['effective_enabled'])
        project_center = next(
            center for center in center_catalog["business_centers"]
            if center["key"] == "construction.center.project"
        )
        project_result = center_activation.run(payload={
            'intent': 'scenario.activation.centers.set',
            'params': {
                'company_id': company.id,
                'update_mode': 'bulk',
                'center_keys': ['construction.center.project'],
            },
        })
        self.assertTrue(project_result['ok'], project_result)
        replacement = center_activation.run(payload={
            'intent': 'scenario.activation.centers.set',
            'params': {
                'company_id': company.id,
                'update_mode': 'bulk',
                'center_keys': ['workspace.home.workbench'],
            },
        })
        self.assertTrue(replacement['ok'], replacement)
        self.assertEqual(
            replacement['data']['scene_keys'],
            sorted(workbench_scene_keys),
        )
        reread = ScenarioActivationCatalogGetHandler(actor).run(payload={
            'intent': 'scenario.activation.catalog.get',
            'params': {'company_id': company.id},
        })['data']
        self.assertFalse(any(
            row['effective_enabled']
            for row in reread['business_scenarios']
            if row['scene_key'] in project_center['scene_keys']
        ))
        cleared = center_activation.run(payload={
            'intent': 'scenario.activation.centers.set',
            'params': {
                'company_id': company.id,
                'update_mode': 'bulk',
                'center_keys': [],
            },
        })
        self.assertTrue(cleared['ok'], cleared)
        self.assertEqual(cleared['data']['center_keys'], [])
        self.assertEqual(cleared['data']['scene_keys'], [])
        self.assertEqual(cleared['data']['enabled_scene_count'], 0)
        self.assertEqual(
            facts('D-12')['company_enabled_scenes']['observed'],
            0,
        )
        ordinary = EnterpriseInitializationDomainGetHandler(
            actor(user=user.id)
        )
        ordinary_result = ordinary.handle({
            'company_id': company.id,
            'domain_id': 'D-12',
        })
        self.assertTrue(ordinary_result['ok'], ordinary_result)
        self.assertEqual(ordinary_result['data']['status'], 'forbidden')
        self.assertEqual(ordinary_result['data']['facts'], [])
        self.assertEqual(ordinary_result['data']['issues'], [])
        self.assertEqual(ordinary_result['data']['actions'], [])
        self.assertEqual(diagnose.handle({'company_id': True})['error']['code'], 400)
