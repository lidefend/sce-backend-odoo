"""Tenant configuration commands use the installed runner and native actor rules."""
from odoo import SUPERUSER_ID
from odoo.exceptions import AccessError
from odoo.tests.common import TransactionCase, tagged, new_test_user
from odoo.addons.smart_core.core.extension_loader import handlers_for_env
from odoo.addons.smart_core.handlers.api_data_write import ApiDataWriteHandler
from .business_case import BusinessTransactionCase


@tagged("post_install", "-at_install", "configuration_pack_execution")
class TestConfigurationPackExecution(TransactionCase):
    def setUp(self):
        super().setUp()
        registration = self.env["sc.tenant.company.registration"].with_user(SUPERUSER_ID)._create_non_customer_space(
            tenant_key="configuration-pack-test", purpose="test", company_name="Configuration pack test")
        company = registration.company_id
        self.actor = new_test_user(self.env(context={**self.env.context, "no_reset_password": True}), login="configuration-pack-actor",
            groups="base.group_user,smart_core.group_smart_core_business_config_admin,smart_core.group_smart_core_non_customer_data_user,smart_construction_core.group_sc_internal_user",
            company_id=company.id, company_ids=[(6, 0, company.ids)])
        self.parent = ApiDataWriteHandler(self.env(user=self.actor.id, su=False,
            context={**self.env.context, "allowed_company_ids": company.ids}))

    def invoke(self, intent, params):
        return self.parent.execute_intent(intent, payload={"params": params})

    def test_configuration_identity_does_not_grant_unregistered_company_data(self):
        actor = new_test_user(self.env(context={**self.env.context, "no_reset_password": True}),
            login="configuration-pack-unregistered", groups="base.group_user,smart_core.group_smart_core_admin")
        parent = ApiDataWriteHandler(self.env(user=actor.id, su=False))
        self.assertTrue(self.invoke("pack.publish", {"pack_id": "unregistered-pack"})["ok"])
        with self.assertRaises(AccessError):
            parent.execute_intent("pack.install", payload={"params": {"pack_id": "unregistered-pack", "confirm": True}})
        record = self.env["sc.pack.registry"].search([("pack_id", "=", "unregistered-pack")])
        self.assertFalse(self.env["sc.pack.installation"].search([("pack_id", "=", record.id)]))

    def test_configuration_identity_does_not_grant_business_contract_read(self):
        model_id = self.env["ir.model"]._get_id("res.partner")
        self.env["ir.model.access"].search([("model_id", "=", model_id), ("perm_read", "=", True)]).write({"perm_read": False})
        with self.assertRaises(AccessError):
            self.invoke("ui.contract.v2", {"model": "res.partner", "view_type": "form"})

    def test_customer_configuration_role_installs_without_platform_identity(self):
        company = self.env["res.company"].create({"name": "Customer configuration scope"})
        BusinessTransactionCase.register_business_company(company, tenant_key="customer-configuration-pack")
        actor = new_test_user(self.env(context={**self.env.context, "no_reset_password": True}),
            login="customer-configuration-pack", company_id=company.id, company_ids=[(6, 0, company.ids)],
            groups="base.group_user,smart_core.group_smart_core_business_config_admin,smart_construction_core.group_sc_internal_user")
        parent = ApiDataWriteHandler(self.env(user=actor.id, su=False,
            context={**self.env.context, "allowed_company_ids": company.ids}))
        self.assertFalse(parent.env.user.has_group("smart_core.group_smart_core_admin"))
        self.assertEqual(parent.env.user._sc_data_company_ids(), company.ids)
        result = parent.execute_intent("pack.publish", payload={"params": {"pack_id": "customer-config-pack"}})
        self.assertTrue(result["ok"], result)
        result = parent.execute_intent("pack.install", payload={"params": {"pack_id": "customer-config-pack", "confirm": True}})
        self.assertTrue(result["ok"], result)
        self.assertEqual(self.env["sc.pack.installation"].search([
            ("pack_id.pack_id", "=", "customer-config-pack")]).company_id, company)

    def test_export_explicit_false_does_not_export_capabilities(self):
        capability = self.env["sc.capability"].create({"key": "no-export-cap", "name": "No export cap", "intent": "system.ping"})
        scene = self.env["sc.scene"].create({"code": "no-export-caps", "name": "No export caps"})
        self.env["sc.scene.tile"].create({"scene_id": scene.id, "capability_id": capability.id})
        for flag in (False, "false"):
            result = self.invoke("scene.template.export", {"code": scene.code, "include_caps": flag})
            self.assertTrue(result["ok"], result)
            self.assertEqual(result["data"]["capabilities"], [])
            self.assertEqual(len(result["data"]["scenes"]), 1)

    def test_registered_configuration_commands_are_not_platform_control(self):
        registry = handlers_for_env(self.parent.env)
        for intent in ("scene.template.export", "scene.template.import", "pack.publish", "pack.catalog",
                       "pack.install", "pack.upgrade", "pack.batch_upgrade", "scene.audit.search"):
            self.assertEqual(registry[intent].execution_contract()["transport"], "intent")
            self.assertEqual(registry[intent].execution_contract()["family"], "configuration_lifecycle")

    def test_configuration_role_is_required_before_mutation(self):
        ordinary = new_test_user(self.env(context={**self.env.context, "no_reset_password": True}), login="configuration-pack-reader", groups="base.group_user")
        parent = ApiDataWriteHandler(self.env(user=ordinary.id, su=False))
        with self.assertRaises(AccessError):
            parent.execute_intent("pack.publish", payload={"pack_id": "denied-pack"})
        self.assertFalse(self.env["sc.pack.registry"].search([("pack_id", "=", "denied-pack")]))

    def test_publish_and_catalog_use_native_records(self):
        result = self.invoke("pack.publish", {"pack_id": "actor-pack", "scenes": [], "capabilities": []})
        self.assertTrue(result["ok"], result)
        record = self.env["sc.pack.registry"].search([("pack_id", "=", "actor-pack")])
        self.assertEqual(record.published_by, self.actor)
        catalog = self.invoke("pack.catalog", {})
        self.assertTrue(catalog["ok"], catalog)
        self.assertIn("actor-pack", [row["pack_id"] for row in catalog["data"]["packs"]])

    def test_export_and_audit_are_configuration_commands(self):
        result = self.invoke("scene.template.export", {"code": "absent-test-scene", "include_caps": False})
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["data"]["scenes"], [])
        self.assertTrue(result["data"]["pack_meta"]["payload_hash"])
        audit = self.invoke("scene.audit.search", {"event": "export"})
        self.assertTrue(audit["ok"], audit)
        self.assertTrue(any(row["actor_user_id"] == self.actor.id for row in audit["data"]["items"]))

    def test_failed_strict_import_rolls_back_earlier_capability_create(self):
        result = self.invoke("scene.template.import", {"strict": True, "capabilities": [{
            "key": "strict.rollback.cap", "name": "Strict rollback", "intent": "system.ping",
            "required_groups": ["missing.config.group"],
        }]})
        self.assertFalse(result["ok"], result)
        self.assertFalse(self.env["sc.capability"].search([("key", "=", "strict.rollback.cap")]))

    def test_actor_record_rule_cannot_be_bypassed_by_configuration_service(self):
        cap = self.env["sc.capability"].create({"key": "actor.rule.cap", "name": "Before", "intent": "system.ping"})
        self.env["ir.rule"].create({"name": "Deny configuration capability write",
            "model_id": self.env["ir.model"]._get_id("sc.capability"),
            "domain_force": "[('id', '!=', %s)]" % cap.id,
            "perm_read": False, "perm_write": True, "perm_create": False, "perm_unlink": False})
        with self.assertRaises(AccessError):
            self.invoke("scene.template.import", {"capabilities": [{"key": cap.key, "name": "Forbidden"}]})
        self.assertEqual(cap.name, "Before")

    def test_foreign_company_installation_is_neither_visible_nor_a_dependency_grant(self):
        other = self.env["res.company"].create({"name": "Foreign pack company"})
        registry = self.env["sc.pack.registry"]
        dependency = registry.create({"pack_id": "foreign-dependency", "name": "Dependency", "pack_version": "1"})
        registry.create({"pack_id": "dependent-pack", "name": "Dependent", "pack_version": "1",
                         "depends_on_ids": [(6, 0, dependency.ids)]})
        self.env["sc.pack.installation"].create({"pack_id": dependency.id, "company_id": other.id,
                                              "installed_version": "foreign-version"})
        catalog = self.invoke("pack.catalog", {})
        row = next(row for row in catalog["data"]["packs"] if row["pack_id"] == dependency.pack_id)
        self.assertIsNone(row["installed_version"])
        result = self.invoke("pack.install", {"pack_id": "dependent-pack", "dry_run": True})
        self.assertFalse(result["ok"], result)
        self.assertEqual(result["error"]["code"], "DEPENDENCY_MISSING")
        with self.assertRaises(AccessError):
            self.invoke("pack.batch_upgrade", {"pack_id": "dependent-pack", "company_ids": other.ids})

    def test_dry_run_string_false_is_a_real_install_and_replay_reuses_company_record(self):
        self.assertTrue(self.invoke("pack.publish", {"pack_id": "install-pack", "scenes": [], "capabilities": []})["ok"])
        result = self.invoke("pack.install", {"pack_id": "install-pack", "dry_run": "false", "confirm": True})
        self.assertTrue(result["ok"], result)
        record = self.env["sc.pack.registry"].search([("pack_id", "=", "install-pack")])
        domain = [("pack_id", "=", record.id), ("company_id", "=", self.parent.env.company.id)]
        self.assertEqual(self.env["sc.pack.installation"].search_count(domain), 1)
        result = self.invoke("pack.upgrade", {"pack_id": "install-pack", "confirm": True})
        self.assertTrue(result["ok"], result)
        self.assertEqual(self.env["sc.pack.installation"].search_count(domain), 1)
        history = self.env["sc.pack.installation"].search(domain).upgrade_history
        self.assertEqual(history[-1]["by"], self.actor.id)
        self.assertIsInstance(history[-1]["at"], str)

    def test_scene_catalog_default_is_explicit_and_never_reads_hidden_preference_target(self):
        hidden = self.env["sc.scene"].create({"code": "hidden-preferred", "name": "Hidden preferred", "active": False})
        self.env["sc.user.preference"].create({"user_id": self.actor.id, "default_scene_id": hidden.id})
        self.env["ir.rule"].create({"name": "Hide preferred scene", "model_id": self.env["ir.model"]._get_id("sc.scene"),
            "domain_force": "[('id', '!=', %s)]" % hidden.id})
        result = self.invoke("scene.catalog", {})
        self.assertTrue(result["ok"], result)
        data = result["data"]
        self.assertNotEqual(data["default_scene"], hidden.code)
        if data["scenes"]:
            self.assertIn(data["default_scene"], [row["code"] for row in data["scenes"]])
        else:
            self.assertIsNone(data["default_scene"])
