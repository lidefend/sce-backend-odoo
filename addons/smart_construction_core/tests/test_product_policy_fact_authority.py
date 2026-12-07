"""Maintained native catalog facts; source files are initialization inputs only."""
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import patch

from odoo.exceptions import AccessError, ValidationError
from odoo.tests.common import TransactionCase, tagged
from odoo.addons.smart_core.delivery.edition_release_snapshot_service import EditionReleaseSnapshotService
from odoo.addons.smart_construction_core.models.support import product_policy_sync


@tagged('post_install', '-at_install', 'sc_gate', 'product_policy_fact_authority')
class TestProductPolicyFactAuthority(TransactionCase):
    def setUp(self):
        super().setUp()
        self.menu = self.env.ref('smart_construction_core.menu_sc_product_scenario_business_config')
        self.project_group = self.env.ref('smart_construction_core.group_sc_cap_project_read')
        self.project_action = self.env['ir.actions.act_window'].create({
            'name': 'Product capability project entry',
            'res_model': 'project.project',
            'view_mode': 'tree,form',
            'groups_id': [(6, 0, self.project_group.ids)],
        })
        self.project_menu = self.env['ir.ui.menu'].create({
            'name': 'Product capability project entry',
            'action': f'{self.project_action._name},{self.project_action.id}',
            'groups_id': [(6, 0, self.project_group.ids)],
        })
        self.project_principal = self.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'Product capability project reader',
            'login': 'product-capability-project-reader',
            'groups_id': [(6, 0, [
                self.env.ref('base.group_user').id,
                self.project_group.id,
            ])],
        })
        self.policy = self.env['sc.product.policy'].create({
            'product_key': 'construction.fact_test', 'base_product_key': 'construction',
            'edition_key': 'fact_test', 'label': 'Maintained catalog test', 'state': 'stable',
            'menu_groups': [{'group_key': 'configuration', 'group_label': 'Configuration', 'menus': []}],
        })
        self.env['ir.config_parameter'].sudo().set_param('smart_core.release_operator.catalog_source_db', self.env.cr.dbname)
        self.service = EditionReleaseSnapshotService(self.env)

    def test_restricted_principal_keeps_only_platform_home_when_business_delivery_denies(self):
        from odoo.addons.smart_core.delivery import effective_delivery_service
        from odoo.addons.smart_core.delivery.runtime_route_authority import published_pairs
        user = self.env["res.users"].with_context(no_reset_password=True).create({
            "name": "Restricted delivery actor", "login": "restricted-delivery-actor",
            "groups_id": [(6, 0, [self.env.ref("base.group_user").id])],
        })
        service = effective_delivery_service.EffectiveDeliveryService(user.with_user(user).env)
        with patch.object(
            effective_delivery_service,
            "_load_platform_release_gate",
            return_value={},
        ):
            result = service.resolve()
            self.assertTrue(
                result.payload["nav"],
                {
                    "route_authority": result.route_authority,
                    "navigation": result.payload.get("navigation"),
                },
            )
            self.assertTrue(published_pairs(result.route_authority))
            self.assertFalse(any(action for _, action in published_pairs(result.route_authority)))
            self.assertTrue(any(row.get("entry_target", {}).get("scene_key") == "workspace.home"
                                for row in result.route_authority["role_home_actions"]))
            self.assertEqual(result.release_gate, {})
        with patch.object(
            effective_delivery_service,
            "_load_platform_release_gate",
            return_value={"fail_closed": True, "reason": "TEST_RELEASE_DENIED"},
        ):
            with self.assertRaisesRegex(AccessError, "TEST_RELEASE_DENIED"):
                service.resolve()

    def test_native_alias_rejects_unresolved_or_contradictory_references(self):
        from odoo.addons.smart_core.delivery import runtime_route_authority
        menu = self.menu
        action = menu.action
        self.assertTrue(action)
        other_action = self.env.ref("smart_construction_core.action_sc_project_list")
        alias = self.env["sc.capability"].create({"key": "test.native.alias", "name": "Native alias"})
        authority = {"primary_actions": [{"menu_id": menu.id, "action_id": action.id}]}
        cases = [
            {"menu_id": menu.id, "action_xmlid": "missing.action"},
            {"action_id": action.id, "action_xmlid": other_action.get_external_id()[other_action.id]},
            {"menu_id": "invalid", "action_id": action.id},
            {"menu_xmlid": "base.group_user", "action_id": action.id},
        ]
        with patch.object(runtime_route_authority, "published_route_authority", return_value=authority):
            for payload in cases:
                with self.subTest(payload=payload):
                    alias.default_payload = payload
                    decision = alias._access_context(self.env.user)
                    self.assertFalse(decision["allowed"])
                    self.assertEqual(decision["reason_code"], "NAVIGATION_AUTHORITY_DENIED")

    def test_native_alias_uses_native_entry_without_global_authority_lookup(self):
        from odoo.addons.smart_core.delivery import runtime_route_authority
        alias = self.env["sc.capability"].create({
            "key": "test.native.supplied.authority",
            "name": "Native supplied authority",
            "default_payload": {
                "menu_id": self.project_menu.id,
                "action_id": self.project_action.id,
            },
        })
        authority = {
            "primary_actions": [{
                "menu_id": self.project_menu.id,
                "action_id": self.project_action.id,
            }],
        }
        with patch.object(
            runtime_route_authority,
            "published_route_authority",
            side_effect=AssertionError("global authority lookup must not run"),
        ):
            decision = alias._access_context(
                self.project_principal,
                published_authority=authority,
            )
        self.assertTrue(decision["allowed"], decision)

    def test_tile_qualifies_its_consumed_target_in_both_directions(self):
        action_denied = self.menu.action
        action_allowed = self.project_action
        self.assertNotEqual(action_denied.id, action_allowed.id)
        cap = self.env["sc.capability"].create({
            "key": "test.tile.effective", "name": "Effective tile target",
            "intent": "ui.contract", "status": "ga",
            "default_payload": {"action_id": action_denied.id},
        })
        scene = self.env["sc.scene"].create({
            "code": "test.tile.effective", "name": "Effective tile target", "is_test": True,
            "tile_ids": [(0, 0, {
                "capability_id": cap.id,
                "payload_override": {"action_id": action_allowed.id},
            })],
        })
        tile = scene.tile_ids
        denied = cap._access_context(self.project_principal)
        self.assertFalse(denied["allowed"], denied)
        self.assertEqual(denied["reason_code"], "NATIVE_ACTION_GROUP_DENIED")
        row = tile.to_public_dict(self.project_principal)
        self.assertEqual(row["payload"]["action_id"], action_allowed.id)
        self.assertTrue(row["allowed"], row)
        projected = scene.to_public_dict(self.project_principal)["tiles"][0]
        self.assertTrue(projected["allowed"], projected)

        self.project_principal.write({"groups_id": [(3, self.project_group.id)]})
        denied_tile = scene.to_public_dict(self.project_principal)["tiles"][0]
        self.assertFalse(denied_tile["allowed"], denied_tile)
        self.assertEqual(denied_tile["reason_code"], "NATIVE_ACTION_GROUP_DENIED")

    def test_published_tile_qualifies_frozen_target_after_draft_changes(self):
        action_denied = self.menu.action
        action_allowed = self.project_action
        cap = self.env["sc.capability"].create({
            "key": "test.tile.frozen", "name": "Frozen tile target",
            "intent": "ui.contract", "status": "ga",
            "default_payload": {"action_id": action_allowed.id},
        })
        scene = self.env["sc.scene"].create({
            "code": "test.tile.frozen", "name": "Frozen tile target", "is_test": True,
            "tile_ids": [(0, 0, {"capability_id": cap.id})],
        })
        scene.action_publish()
        cap.default_payload = {"action_id": action_denied.id}
        denied = cap._access_context(self.project_principal)
        self.assertFalse(denied["allowed"], denied)
        self.assertEqual(denied["reason_code"], "NATIVE_ACTION_GROUP_DENIED")
        row = scene.to_public_dict(self.project_principal)["tiles"][0]
        self.assertEqual(row["payload"]["action_id"], action_allowed.id)
        self.assertTrue(row["allowed"], row)
        # Reading the declaration for qualification must not call a consumer.
        with patch.object(type(cap), "_access_context", side_effect=AssertionError("recursive access consumer")):
            self.assertEqual(
                scene.to_effective_definition_dict()["tiles"][0]["payload"]["action_id"],
                action_allowed.id,
            )

    def test_candidate_catalog_never_publishes_discovered_entries(self):
        from odoo.addons.smart_core.delivery.product_policy_catalog_sync_service import ProductPolicyCatalogSyncService
        from odoo.addons.smart_core.delivery.product_policy_service import ProductPolicyService
        service = ProductPolicyCatalogSyncService(self.env)
        catalog = service.build_catalog_policy_payload(product_key="construction.candidate_only")
        menus = [row for group in catalog["menu_groups"] for row in group["menus"]]
        self.assertTrue(menus)
        self.assertTrue(all(not row["enabled"] and row["release_state"] == "hidden" for row in menus))
        with patch.object(ProductPolicyService, "_catalog_backed_policy", side_effect=AssertionError("runtime read discovery")):
            ProductPolicyService(self.env).get_policy(product_key="construction.candidate_only", enforce_release=True, enforce_access=True)

    def test_shared_resolution_matches_direct_authority_and_company_roundtrip(self):
        from odoo.addons.smart_core.delivery.effective_delivery_service import EffectiveDeliveryService
        from odoo.addons.smart_core.delivery.runtime_route_authority import published_route_authority, published_pairs
        company_a = self.env.company
        company_b = self.env["res.company"].create({"name": "Effective delivery test B"})
        self.env.user.write({"company_ids": [(4, company_b.id)]})
        for company in (company_a, company_b, company_a):
            env = self.env(context=dict(self.env.context, allowed_company_ids=[company.id]))
            solved = EffectiveDeliveryService(env).resolve()
            direct = published_route_authority(env)
            self.assertEqual(published_pairs(direct), published_pairs(solved.route_authority))
            self.assertEqual(direct["principal_scope"]["company_id"], company.id)

    def _maintain(self):
        self.policy.set_native_menu_publication(self.menu.id, 'configuration', 'released')
        return self.service.build_policy_draft_contract(product_key=self.policy.product_key)

    def test_complete_policy_changes_invalidate_candidate_without_page_changes(self):
        self._maintain()
        for field, value in (
            ('scenes', [{'key': 'maintained_scene', 'label': 'New scene'}]),
            ('capabilities', [{'key': 'maintained_capability'}]),
            ('label', 'Changed product label'),
        ):
            with self.subTest(field=field):
                before = self.service.build_policy_draft_contract(product_key=self.policy.product_key)
                candidate = SimpleNamespace(product_key=self.policy.product_key,
                                            meta_json={'release_draft': deepcopy(before)})
                self.service.assert_candidate_matches_current_draft(candidate)
                self.policy.write({field: value})
                after = self.service.build_policy_draft_contract(product_key=self.policy.product_key)
                self.assertEqual(before['fingerprint'], after['fingerprint'])
                self.assertNotEqual(before['policy_sha256'], after['policy_sha256'])
                with self.assertRaisesRegex(ValueError, 'CANDIDATE_DRAFT_OUTDATED'):
                    self.service.assert_candidate_matches_current_draft(candidate)
                candidate.meta_json = {'release_draft': after}
                self.service.assert_candidate_matches_current_draft(candidate)

    def test_existing_archived_empty_policy_does_not_read_seed(self):
        self.policy.write({'active': False, 'menu_groups': []})
        with patch.object(product_policy_sync, 'load_locked_menu_policy_contract', side_effect=AssertionError('seed read')):
            result = self.env['sc.product.policy'].synchronize_locked_formal_menu_policy(self.policy.product_key)
        self.assertEqual(result['policy'], self.policy)
        self.assertFalse(result['changed'])
        self.assertFalse(self.policy.active)
        self.assertFalse(self.policy.menu_groups)

    def test_native_entry_can_be_maintained_without_file_membership(self):
        snapshots_before = self.env['sc.edition.release.snapshot'].search_count([])
        draft = self._maintain()
        self.assertEqual(draft['blocking_issue_count'], 0, draft['preflight_checks'])
        self.assertEqual(draft['pages'][0]['menu_xmlid'], self.menu.get_external_id()[self.menu.id])
        self.assertEqual(draft['pages'][0]['res_model'], 'sc.product.scenario')
        self.assertEqual(self.env['sc.edition.release.snapshot'].search_count([]), snapshots_before)
        self.policy.set_native_menu_publication(self.menu.id, 'configuration', 'preview')
        self.assertEqual(len(self.policy.menu_groups[0]['menus']), 1)

    def test_catalog_entry_handler_returns_policy_capability_and_readback(self):
        from odoo.addons.smart_core.handlers.release_operator import (
            ReleaseOperatorAddCatalogEntryHandler,
        )

        handler = ReleaseOperatorAddCatalogEntryHandler(self.env)
        result = handler.handle({
            'product_key': self.policy.product_key,
            'menu_id': self.menu.id,
            'center_key': 'configuration',
            'release_state': 'preview',
        })
        data = result['data']
        menu_xmlid = self.menu.get_external_id()[self.menu.id]
        action_xmlid = self.menu.action.get_external_id()[self.menu.action.id]
        self.assertEqual(data['action']['product_key'], self.policy.product_key)
        self.assertEqual(data['action']['entry']['menu_xmlid'], menu_xmlid)
        self.assertEqual(data['readback']['menu_xmlid'], menu_xmlid)
        self.assertEqual(data['readback']['action_xmlid'], action_xmlid)
        self.assertEqual(data['readback']['release_state'], 'preview')
        self.assertEqual(data['readback']['product_key'], self.policy.product_key)
        self.assertEqual(data['readback']['group_key'], 'configuration')
        self.assertIn('surface', data)
        self.policy.invalidate_recordset()
        selected = [
            menu
            for group in self.policy.menu_groups
            for menu in group.get('menus') or []
            if menu.get('menu_xmlid') == menu_xmlid
        ]
        self.assertEqual(len(selected), 1)
        capabilities = [
            capability
            for capability in self.policy.capabilities
            if capability.get('menu_xmlid') == menu_xmlid
        ]
        self.assertEqual(len(capabilities), 1)
        self.assertEqual(capabilities[0]['group_key'], 'configuration')

    def test_menu_policy_capability_is_entry_alias_not_business_capability(self):
        self._maintain()
        capability = self.policy._capabilities_from_user_confirmed_menu_groups(
            self.policy.menu_groups
        )[0]
        self.assertEqual(capability['identity_kind'], 'entry_compatibility_alias')
        self.assertFalse(capability['business_capability'])
        self.assertEqual(capability['qualification_authority'], 'published_product_release')

    def test_invalid_group_does_not_mutate_policy(self):
        before = deepcopy(self.policy.menu_groups)
        with self.assertRaises(ValidationError):
            self.policy.set_native_menu_publication(self.menu.id, 'unknown')
        self.assertEqual(self.policy.menu_groups, before)

    def test_business_role_does_not_acquire_product_publishing_rights(self):
        user = self.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'Business configuration only', 'login': 'fact_policy_role_test',
            'groups_id': [(6, 0, [self.env.ref('base.group_user').id,
                self.env.ref('smart_construction_core.group_sc_cap_business_config_admin').id])],
        })
        with self.assertRaises(AccessError):
            self.policy.with_user(user).set_native_menu_publication(self.menu.id, 'configuration', 'released')

    def test_runtime_consumes_published_catalog_until_next_publication(self):
        import hashlib
        import json
        from odoo.addons.smart_core.delivery.product_policy_service import ProductPolicyService
        self._maintain()
        self.env['ir.config_parameter'].sudo().set_param('smart_core.platform_release_db', self.env.cr.dbname)
        original = self.policy.to_runtime_dict()
        digest = hashlib.sha256(json.dumps(original, ensure_ascii=False, sort_keys=True, default=str,
                                          separators=(',', ':')).encode()).hexdigest()
        self.env['sc.edition.release.snapshot'].create({
            'product_key': self.policy.product_key, 'base_product_key': 'construction',
            'edition_key': 'fact_test', 'label': 'Published catalog', 'version': 'test',
            'state': 'released', 'is_active': True, 'source_policy_id': self.policy.id,
            'snapshot_json': {'policy_snapshot_schema': 'maintained_product_policy.v1',
                              'policy': original, 'policy_sha256': digest},
        })
        self.policy.set_native_menu_publication(self.menu.id, 'configuration', 'hidden')
        runtime = ProductPolicyService(self.env).get_policy(product_key=self.policy.product_key, enforce_release=True)
        self.assertEqual(runtime['menu_groups'], original['menu_groups'])
        draft = self.service.build_policy_draft_contract(product_key=self.policy.product_key)
        self.assertEqual(draft['page_count'], 0)

    def test_legacy_published_catalog_requires_explicit_refreeze_before_edit(self):
        self._maintain()
        self.env['sc.edition.release.snapshot'].create({
            'product_key': self.policy.product_key, 'base_product_key': 'construction',
            'edition_key': 'fact_test', 'label': 'Legacy catalog', 'version': 'test',
            'state': 'released', 'is_active': True, 'source_policy_id': self.policy.id,
            'snapshot_json': {'policy': {'product_key': self.policy.product_key}},
        })
        with self.assertRaisesRegex(ValidationError, 'Re-freeze'):
            self.policy.set_native_menu_publication(self.menu.id, 'configuration', 'hidden')

    def test_cross_database_legacy_publication_blocks_draft_edit(self):
        from contextlib import nullcontext
        from odoo.addons.smart_core.delivery import product_policy_service as module
        self._maintain()
        self.env['ir.config_parameter'].sudo().set_param('smart_core.platform_release_db', 'declared_test_release')
        record = SimpleNamespace(snapshot_json={'policy': {'product_key': self.policy.product_key}})
        model = SimpleNamespace(search=lambda *args, **kwargs: record)
        model.sudo = lambda: model
        remote = {'sc.edition.release.snapshot': model}
        with patch.object(module.ProductPolicyService, '_platform_policy_db', return_value='declared_test_release'), \
             patch.object(module, 'Registry', return_value=SimpleNamespace(cursor=lambda: nullcontext(object()))), \
             patch.object(module, 'api', SimpleNamespace(Environment=lambda *args: remote)):
            with self.assertRaisesRegex(ValidationError, 'LEGACY_PUBLISHED_POLICY_REQUIRES_REFREEZE'):
                self.policy.set_native_menu_publication(self.menu.id, 'configuration', 'hidden')
        self.assertEqual(self.policy.menu_groups[0]['menus'][0]['release_state'], 'released')

    def test_unknown_published_schema_never_falls_back_to_draft(self):
        from odoo.addons.smart_core.delivery.product_policy_service import ProductPolicyService
        self._maintain()
        self.env['ir.config_parameter'].sudo().set_param('smart_core.platform_release_db', self.env.cr.dbname)
        self.env['sc.edition.release.snapshot'].create({
            'product_key': self.policy.product_key, 'base_product_key': 'construction',
            'edition_key': 'fact_test', 'label': 'Unsupported catalog', 'version': 'test',
            'state': 'released', 'is_active': True, 'source_policy_id': self.policy.id,
            'snapshot_json': {'policy_snapshot_schema': 'future.or.corrupt'},
        })
        with self.assertRaisesRegex(ValueError, 'SCHEMA_UNSUPPORTED'):
            ProductPolicyService(self.env).get_policy(product_key=self.policy.product_key, enforce_release=True)

    def test_runtime_gate_rejects_corrupt_published_catalog_and_pages(self):
        import hashlib
        import json
        from odoo.addons.smart_core.handlers.system_init import _release_gate_page_contract_from_snapshot
        draft = self._maintain()
        original = self.service._compose_policy_draft(self.policy.to_runtime_dict())
        frozen = {'policy_snapshot_schema': 'maintained_product_policy.v1', 'policy': original,
                  'policy_sha256': hashlib.sha256(json.dumps(original, ensure_ascii=False, sort_keys=True,
                                      default=str, separators=(',', ':')).encode()).hexdigest()}
        snapshot = {'product_key': self.policy.product_key, 'snapshot_json': frozen,
                    'meta_json': {'release_draft': deepcopy(draft)}}
        gate = _release_gate_page_contract_from_snapshot(snapshot)
        self.assertEqual(gate['menu_release_states'][self.menu.get_external_id()[self.menu.id]], 'released')
        gate_with_centers = _release_gate_page_contract_from_snapshot(
            snapshot,
            env=self.env,
        )
        menu_xmlid = self.menu.get_external_id()[self.menu.id]
        self.assertEqual(
            gate_with_centers['entry_centers'][menu_xmlid]['center_key'],
            self.policy.menu_groups[0]['center_key'],
        )
        self.assertEqual(
            gate_with_centers['entry_centers'][menu_xmlid]['center_label'],
            self.policy.menu_groups[0]['group_label'],
        )
        snapshot['meta_json']['release_draft']['pages'][0]['res_model'] = 'res.partner'
        with self.assertRaisesRegex(ValueError, 'PAGES_FINGERPRINT_MISMATCH'):
            _release_gate_page_contract_from_snapshot(snapshot)
        frozen['policy']['label'] = 'tampered'
        with self.assertRaisesRegex(ValueError, 'POLICY_DIGEST_MISMATCH'):
            _release_gate_page_contract_from_snapshot(snapshot)

    def test_native_xmlid_and_action_model_mismatches_block_release(self):
        page = self._maintain()['pages'][0]
        for changed, expected in [
            ({'menu_xmlid': 'base.menu_administration'}, 'SOURCE_MENU_XMLID_MISMATCH'),
            ({'action_xmlid': 'base.action_res_users'}, 'SOURCE_ACTION_XMLID_MISMATCH'),
            ({'res_model': 'res.partner'}, 'SOURCE_ACTION_MODEL_MISMATCH'),
        ]:
            with self.subTest(expected=expected):
                issues = self.service._source_target_issues(self.env, [{**page, **changed}])
                self.assertIn(expected, {item['code'] for item in issues})

    def test_frozen_publication_is_independent_of_later_draft_edits(self):
        draft = self._maintain()
        snapshot = SimpleNamespace(meta_json={'release_draft': deepcopy(draft)},
            snapshot_json={'policy': self.service._compose_policy_draft(self.policy.to_runtime_dict())},
            product_key=self.policy.product_key, source_policy_id=self.policy)
        self.policy.set_native_menu_publication(self.menu.id, 'configuration', 'hidden')
        self.assertTrue(self.service.assert_frozen_release_integrity(snapshot)['exact_match'])
        for schema in ('future', '', None):
            snapshot.snapshot_json['policy_snapshot_schema'] = schema
            with self.assertRaisesRegex(ValueError, 'SCHEMA_UNSUPPORTED'):
                self.service.assert_frozen_release_integrity(snapshot)
        snapshot.snapshot_json.pop('policy_snapshot_schema')
        snapshot.meta_json['release_draft']['pages'][0]['action_id'] += 1
        with self.assertRaisesRegex(ValueError, 'FINGERPRINT_MISMATCH'):
            self.service.assert_frozen_release_integrity(snapshot)

    def test_center_draft_publish_and_rollback_share_one_policy_authority(self):
        from odoo.addons.smart_core.delivery.product_policy_service import (
            ProductPolicyService,
        )
        from odoo.addons.smart_core.handlers.release_operator import (
            ReleaseOperatorUpdatePolicyHandler,
        )

        project_menu = self.env.ref(
            'smart_construction_core.menu_sc_project_project'
        )
        contract_menu = self.env.ref(
            'smart_construction_core.menu_sc_p1_daily_contract'
        )

        def menu_row(menu, release_state='released'):
            action = menu.action
            return {
                'menu_id': menu.id,
                'action_id': action.id,
                'menu_xmlid': menu.get_external_id()[menu.id],
                'action_xmlid': action.get_external_id()[action.id],
                'res_model': action.res_model,
                'label': menu.name,
                'page_label': menu.name,
                'page_key': menu.get_external_id()[menu.id],
                'menu_key': menu.get_external_id()[menu.id],
                'enabled': True,
                'release_state': release_state,
            }

        product_key = 'construction.scene_center_test'
        policy = self.env['sc.product.policy'].create({
            'product_key': product_key,
            'base_product_key': 'construction',
            'edition_key': 'scene_center_test',
            'label': 'Scene center test',
            'state': 'stable',
            'access_level': 'public',
            'menu_groups': [
                {
                    'center_key': 'construction.center.project',
                    'group_key': 'construction.center.project',
                    'group_label': '项目中心',
                    'sequence': 20,
                    'menus': [menu_row(project_menu)],
                },
                {
                    'center_key': 'construction.center.contract',
                    'group_key': 'construction.center.contract',
                    'group_label': '合同中心',
                    'sequence': 30,
                    'menus': [menu_row(contract_menu)],
                },
            ],
        })
        self.env['ir.config_parameter'].sudo().set_param(
            'smart_core.platform_release_db',
            self.env.cr.dbname,
        )
        self.env['ir.config_parameter'].sudo().set_param(
            'smart_core.release_operator.catalog_source_db',
            self.env.cr.dbname,
        )
        old = self.service.freeze_release_surface(
            product_key=product_key,
            version='centers-old',
            replace_active=True,
            note='old center baseline',
        )
        old_snapshot = self.env['sc.edition.release.snapshot'].sudo().browse(
            old['id']
        )
        old_policy = deepcopy(old_snapshot.snapshot_json['policy'])
        runtime_service = ProductPolicyService(self.env)
        published_old = runtime_service.get_policy(
            product_key=product_key,
            enforce_release=True,
        )
        self.assertEqual(
            published_old['menu_groups'][0]['group_label'],
            '项目中心',
        )

        handler = ReleaseOperatorUpdatePolicyHandler(self.env)
        result = handler.handle({
            'product_key': product_key,
            'center_updates': [
                {
                    'center_key': 'construction.center.project',
                    'label': '项目交付中心',
                    'sequence': 25,
                }
            ],
            'entry_placements': [
                {
                    'menu_xmlid': project_menu.get_external_id()[project_menu.id],
                    'center_key': 'construction.center.contract',
                }
            ],
        })
        self.assertEqual(
            result['data']['policy']['menu_groups'][0]['group_label'],
            '项目交付中心',
        )
        still_published = runtime_service.get_policy(
            product_key=product_key,
            enforce_release=True,
        )
        self.assertEqual(
            still_published['menu_groups'][0]['group_label'],
            '项目中心',
        )

        new = self.service.freeze_release_surface(
            product_key=product_key,
            version='centers-new',
            replace_active=True,
            note='new center baseline',
        )
        published_new = runtime_service.get_policy(
            product_key=product_key,
            enforce_release=True,
        )
        project_center = next(
            row
            for row in published_new['menu_groups']
            if row['center_key'] == 'construction.center.project'
        )
        contract_center = next(
            row
            for row in published_new['menu_groups']
            if row['center_key'] == 'construction.center.contract'
        )
        self.assertEqual(project_center['group_label'], '项目交付中心')
        self.assertEqual(project_center['sequence'], 25)
        self.assertEqual(len(project_center['menus']), 0)
        self.assertIn(
            project_menu.get_external_id()[project_menu.id],
            {row['menu_xmlid'] for row in contract_center['menus']},
        )
        self.assertEqual(old_snapshot.snapshot_json['policy'], old_policy)

        rollback = self.service.rollback_to_snapshot(
            product_key=product_key,
            target_snapshot_id=old['id'],
        )
        self.assertEqual(rollback['id'], old['id'])
        published_rollback = runtime_service.get_policy(
            product_key=product_key,
            enforce_release=True,
        )
        self.assertEqual(
            published_rollback['menu_groups'][0]['group_label'],
            '项目中心',
        )
        self.assertEqual(
            published_rollback['menu_groups'][0]['menus'][0]['menu_xmlid'],
            project_menu.get_external_id()[project_menu.id],
        )
        self.assertNotEqual(new['id'], old['id'])

    def test_published_center_fields_override_live_scenario_names_and_order(self):
        from odoo.addons.smart_construction_core.services.scenario_surface_projection import (
            composition_center_for_leaf,
        )

        center = composition_center_for_leaf(
            {
                'policy_center_key': 'construction.center.project',
                'policy_center_label': '项目交付中心',
                'policy_center_sequence': 25,
            },
            {
                'center_key': 'construction.center.contract',
                'center_name': '旧合同名称',
                'center_sequence': 99,
            },
        )
        self.assertEqual(center['key'], 'construction.center.project')
        self.assertEqual(center['name'], '项目交付中心')
        self.assertEqual(center['sequence'], 25)
        self.assertTrue(center['published_center'])
