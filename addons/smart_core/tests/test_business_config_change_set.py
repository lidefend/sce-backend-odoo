# -*- coding: utf-8 -*-
from unittest.mock import patch

from datetime import timedelta
from dataclasses import fields as dataclass_fields

from odoo.addons.smart_core.core.node_component_capabilities import NODE_CAPABILITIES, DRAFT_FEEDBACK_CAPABILITY

from odoo import fields
from odoo.exceptions import AccessError, ValidationError
from odoo.tests.common import TransactionCase, tagged

from odoo.addons.smart_core.handlers.business_config_change_set import (
    BusinessConfigChangeSetGetHandler,
    BusinessConfigChangeSetOpenHandler,
    BusinessConfigChangeSetPreviewHandler,
    BusinessConfigChangeSetPublishHandler,
    BusinessConfigChangeSetRollbackHandler,
    BusinessConfigChangeSetStageHandler,
    BusinessConfigChangeSetValidateHandler,
    BusinessConfigMutationAuditSnapshotHandler,
)
from odoo.addons.smart_core.handlers.form_field_configuration import (
    BusinessConfigAnalysisAuditHandler,
    BusinessConfigListSearchAuditHandler,
)
from odoo.addons.smart_core.app_config_engine.services.assemblers.page_assembler import PageAssembler
from odoo.addons.smart_core.model.ui_business_config_change_set import stable_payload_hash
from odoo.addons.smart_core.model.ui_business_config_contract import ViewOrchestrationContractProjection


@tagged("post_install", "-at_install", "smart_core", "business_config_change_set")
class TestBusinessConfigChangeSet(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        registration = cls.env["sc.tenant.company.registration"].sudo()._create_non_customer_space(
            tenant_key="change-set-lifecycle-test", purpose="test", company_name="Change Set Test Space",
        )
        cls.env = cls.env["res.company"].with_company(registration.company_id).env
        group_data = cls.env.ref("smart_core.group_smart_core_non_customer_data_user")
        group_user = cls.env.ref("base.group_user")
        group_config = cls.env.ref("smart_core.group_smart_core_business_config_admin")
        cls.admin = cls.env["res.users"].with_context(no_reset_password=True).create({
            "name": "Change Set Admin", "login": "change_set_admin", "email": "change-set-admin@example.test",
            "groups_id": [(6, 0, [group_user.id, group_config.id, group_data.id])],
        })
        cls.other_admin = cls.env["res.users"].with_context(no_reset_password=True).create({
            "name": "Other Change Set Admin", "login": "other_change_set_admin", "email": "other-change-set-admin@example.test",
            "groups_id": [(6, 0, [group_user.id, group_config.id, group_data.id])],
        })
        cls.ordinary = cls.env["res.users"].with_context(no_reset_password=True).create({
            "name": "Ordinary User", "login": "ordinary_change_set_user", "email": "ordinary-change-set@example.test",
            "groups_id": [(6, 0, [group_user.id, group_data.id])],
        })

    def test_retired_migration_context_cannot_bypass_publication_validation(self):
        Contract = self.env["ui.business.config.contract"].with_context(
            contract_lifecycle_migration_reseal=True,
        )
        with patch.object(type(Contract), "_runtime_contract_validation", return_value={
            "valid": False, "reason_codes": ["TEST_INVALID_RUNTIME_CONTRACT"],
        }):
            with self.assertRaisesRegex(ValidationError, "TEST_INVALID_RUNTIME_CONTRACT"), self.env.cr.savepoint():
                Contract.create({
                    "name": "test.retired.migration.context", "model": "res.partner", "view_type": "form",
                    "company_id": self.env.company.id, "status": "published",
                    "contract_json": {"view_orchestration": {"context": {"source_status": "product_release"},
                        "views": {"form": {"columns": 2}}}},
                })
        self.assertFalse(Contract.search([("name", "=", "test.retired.migration.context")]))

    def test_role_only_write_cannot_retarget_published_layout(self):
        contract = self.env["ui.business.config.contract"].create({
            "name": "test.global.layout.role.write", "model": "res.partner", "view_type": "form",
            "company_id": self.env.company.id, "role_key": False, "status": "published",
            "contract_json": {"view_orchestration": {"context": {"source_status": "product_release"},
                "views": {"form": {"columns": 2}}}},
        })
        fields_to_read = ["role_key", "contract_json", "payload_sha256", "definition_sha256", "status", "version_no"]
        before = contract.read(fields_to_read)
        versions = self.env["ui.business.config.contract.version"]
        count_before = versions.search_count([("contract_id", "=", contract.id)])
        with self.assertRaisesRegex(ValidationError, "CONFIG_ROLE_STRUCTURE_FORBIDDEN"):
            with self.env.cr.savepoint():
                contract.write({"role_key": "finance"})
        contract.invalidate_recordset()
        self.assertEqual(contract.read(fields_to_read), before)
        self.assertEqual(versions.search_count([("contract_id", "=", contract.id)]), count_before)

    def test_form_stage_separates_owner_from_global_layout_scope(self):
        env, draft = self._open()
        staged = self._stage(env, draft, "test.owner.global.layout")
        item = env["ui.business.config.change.set.item"].browse(staged["items"][0]["id"])
        self.assertEqual(item.change_set_id.role_key, "config_admin")
        self.assertFalse(item.role_key)
        BusinessConfigChangeSetStageHandler(env)._authenticate_item(item)
        with self.assertRaisesRegex(ValidationError, "CHANGE_SET_SCOPE_FORBIDDEN"):
            BusinessConfigChangeSetStageHandler(self._env(self.other_admin))._authenticate_item(item)

    def test_form_permissions_target_role_survives_owner_lifecycle(self):
        env, draft = self._open()
        params = {"change_set_token": draft["token"], "role_key": "config_admin"}
        result = BusinessConfigChangeSetStageHandler(env).handle(payload={"params": {
            **params, "target_role_key": "finance", "config_type": "form", "target_key": "test.permission.target",
            "model": "res.partner", "view_type": "form", "draft_payload": {
                "view_orchestration": {"views": {"form": {"fields": [{"name": "name", "readonly": True}]}}}},
        }})
        self.assertTrue(result["ok"], result)
        item = env["ui.business.config.change.set.item"].browse(result["data"]["items"][0]["id"])
        self.assertEqual(item.role_key, "finance")
        with self.assertRaisesRegex(ValidationError, "CHANGE_SET_ROLE_MISMATCH"):
            BusinessConfigChangeSetGetHandler(env).handle(payload={"params": {**params, "role_key": "finance"}})
        preview = BusinessConfigChangeSetPreviewHandler(env).handle(payload={"params": params})
        self.assertTrue(preview["ok"], preview)
        self.assertEqual(preview["data"]["preview"]["role_key"], "config_admin")
        validated = BusinessConfigChangeSetValidateHandler(env).handle(payload={"params": params})
        self.assertEqual(validated["data"]["state"], "ready")
        published = BusinessConfigChangeSetPublishHandler(env).handle(payload={"params": {**params, "request_id": "permission-target-publish"}})
        self.assertTrue(published["ok"], published)
        contract = env["ui.business.config.contract"].search([("name", "=", "test.permission.target")])
        self.assertEqual(contract.role_key, "finance")
        rolled = BusinessConfigChangeSetRollbackHandler(env).handle(payload={"params": {**params, "request_id": "permission-target-rollback"}})
        self.assertTrue(rolled["ok"], rolled)
        self.assertFalse(contract.active)

    def test_global_layout_owner_preview_publish_and_rollback(self):
        from odoo.addons.smart_core.handlers.ui_contract_v2 import UiContractV2Handler, authoritative_form_role_key
        from odoo.addons.smart_core.delivery.scene_shell_compiler import native_delegate_scene_key
        owner_role = authoritative_form_role_key(self._env(self.admin))
        env, draft = self._open(role_key=owner_role)
        view = self.env.ref("base.view_partner_form")
        action = self.env["ir.actions.act_window"].create({
            "name": "Synthetic native form configuration", "res_model": "res.partner",
            "view_mode": "form", "view_id": view.id,
        })
        request = {"op": "model", "model": "res.partner", "view_type": "form", "view_id": view.id,
                   "action_id": action.id, "render_profile": "create",
                   "scene_key": native_delegate_scene_key(action_id=action.id),
                   "client_type": "web_pc",
                   "accepted_contract_versions": ["2.7.x"],
                   "client_contract_capabilities": ["view.form.v1", "view.tree.v1", *NODE_CAPABILITIES.values(), DRAFT_FEEDBACK_CAPABILITY]}
        def load(**extra):
            result = UiContractV2Handler(env, su_env=env["ir.model"].sudo().env).handle({**request, **extra})
            result = result.to_legacy_dict() if hasattr(result, "to_legacy_dict") else result
            self.assertIs(result.get("ok"), True, result)
            return result["data"]
        def nodes(rows):
            for row in rows:
                yield row
                yield from nodes(row.get("children") or [])
        baseline = load()
        group = next(row for row in nodes(baseline["layoutContract"]["containerTree"])
                     if row.get("type") == "group" and row.get("nativeLocator")
                     and any(child.get("type") == "field" for child in row.get("children", [])))
        target_columns = 4 if group["columns"] != 4 else 2
        # Same exact native binding emitted by the production designer bindNode.
        self.assertTrue(group.get("occurrenceIndex"), group)
        expected = {"type": "group", "name": group.get("name"),
                    "occurrence_index": group["occurrenceIndex"]}
        params = {"change_set_token": draft["token"], "role_key": owner_role,
                  "client_type": "web_pc",
                  "client_contract_capabilities": ["view.form.v1", *NODE_CAPABILITIES.values(), DRAFT_FEEDBACK_CAPABILITY]}
        result = BusinessConfigChangeSetStageHandler(env).handle(payload={"params": {
            **params, "config_type": "form", "target_role_key": "", "target_key": "test.global.compiled.layout",
            "model": "res.partner", "view_type": "form", "action_id": action.id, "view_id": view.id,
            "draft_payload": {"view_orchestration": {"views": {"form": {"node_patches": [{
                "target": group["nativeLocator"], "expected": expected, "set": {"columns": target_columns},
            }]}}}},
        }})
        self.assertTrue(result["ok"], result)
        preview = BusinessConfigChangeSetPreviewHandler(env).handle(payload={"params": params})
        self.assertTrue(preview["ok"], preview)
        def columns(data):
            return next(row["columns"] for row in nodes(data["layoutContract"]["containerTree"])
                        if row.get("nativeLocator") == group["nativeLocator"])
        self.assertEqual(columns(load(preview_token=preview["data"]["preview"]["token"], preview_role_key=owner_role)), target_columns)
        validated = BusinessConfigChangeSetValidateHandler(env).handle(payload={"params": params})
        self.assertEqual(validated["data"]["state"], "ready")
        published = BusinessConfigChangeSetPublishHandler(env).handle(payload={"params": {**params, "request_id": "global-layout-publish"}})
        self.assertTrue(published["ok"], published)
        self.assertEqual(columns(load()), target_columns)
        rolled = BusinessConfigChangeSetRollbackHandler(env).handle(payload={"params": {**params, "request_id": "global-layout-rollback"}})
        self.assertTrue(rolled["ok"], rolled)
        self.assertEqual(columns(load()), group["columns"])

    def test_native_overlay_publication_rejects_unbound_and_stale_targets(self):
        from odoo.addons.smart_core.core.form_configuration_compiler import FormConfigurationError
        view = self.env.ref("base.view_partner_form")
        action = self.env["ir.actions.act_window"].create({
            "name": "Synthetic unbound configuration", "res_model": "res.partner", "view_mode": "form",
            "view_id": self.env["ir.ui.view"].create({
                "name": "Synthetic different form", "model": "res.partner", "type": "form",
                "arch": '<form><field name="name"/></form>',
            }).id,
        })
        contract = self.env["ui.business.config.contract"].create({
            "name": "test.native.overlay.invalid", "model": "res.partner", "view_type": "form",
            "company_id": self.env.company.id, "action_id": action.id, "view_id": view.id,
            "contract_json": {"view_orchestration": {
                "context": {"source": "smart_core.lowcode.business_config", "source_status": "tenant_runtime"},
                "views": {"form": {"node_patches": [{
                    "target": "missing-native-node", "expected": {"type": "group", "name": "missing", "occurrence_index": 1},
                    "set": {"columns": 2},
                }]}}}},
        })
        with self.assertRaisesRegex(ValidationError, "ACTION_VIEW_REQUEST_OVERRIDE_DENIED"):
            contract._publication_gate_for(contract)
        action.view_id = view
        with self.assertRaisesRegex(FormConfigurationError, "CONFIG_TARGET_STALE"):
            contract._publication_gate_for(contract)
        self.assertEqual(contract.status, "draft")
        self.assertFalse(self.env["ui.business.config.contract.version"].search_count([("contract_id", "=", contract.id)]))

    def _env(self, user):
        return self.env(user=user, context={**self.env.context, "allowed_company_ids": [self.env.company.id]})

    def _open(self, role_key="config_admin"):
        env = self._env(self.admin)
        result = BusinessConfigChangeSetOpenHandler(env).handle(payload={"params": {"role_key": role_key}})
        self.assertTrue(result["ok"], result)
        return env, result["data"]

    def _payload(self, field_name="name"):
        return {"view_orchestration": {"views": {"form": {
            "composition_mode": "entry_semantic_surface",
            "identity_fields": [field_name],
            "sections": [{"key": "identity", "title": "Identity", "fields": [field_name]}],
            "fields": [{"name": field_name}],
        }}}}

    def _stage(self, env, change_set, target):
        result = BusinessConfigChangeSetStageHandler(env).handle(payload={"params": {
            "change_set_token": change_set["token"], "role_key": "config_admin", "config_type": "form",
            "target_key": target, "model": "res.partner", "view_type": "form", "draft_payload": self._payload(),
            "diff_summary": {"summary": "测试配置"},
        }})
        self.assertTrue(result["ok"], result)
        return result["data"]

    def _audit(self, handler_class, env, **params):
        handler = handler_class(env)
        handler.params = params
        return handler.handle()["data"]

    def _designer_target(self, model, action_id, view_id, role_key=""):
        return "view_orchestration:%s:form:action:%s:view:%s:role:%s" % (model, action_id, view_id, role_key)

    def _designer_stage(self, env, change_set, target, *, model="res.partner", action_id=0, view_id=0, **extra):
        result = BusinessConfigChangeSetStageHandler(env).handle(payload={"params": {
            "change_set_token": change_set["token"], "role_key": "config_admin", "config_type": "form",
            "target_key": target, "model": model, "view_type": "form", "action_id": action_id, "view_id": view_id,
            "draft_payload": self._payload(), "diff_summary": {"summary": "测试配置"}, **extra,
        }})
        self.assertTrue(result["ok"], result)
        return result["data"]

    def _draft_rows(self, env):
        return env["ui.business.config.change.set"].sudo().search_read([], ["state", "write_date", "name"], order="id")

    def _item_rows(self, env, change_set_id):
        return env["ui.business.config.change.set.item"].sudo().search_read(
            [("change_set_id", "=", change_set_id)],
            ["target_key", "model", "action_id", "view_id", "draft_payload", "base_payload_hash", "base_version_no"],
            order="id",
        )

    def test_open_resumes_the_existing_designer_draft_instead_of_creating_one(self):
        """Emitting `open` is not proof of authorship: `open` returns an existing draft."""
        env, draft = self._open()
        target = self._designer_target("res.partner", 785, 1651)
        self._designer_stage(env, draft, target, action_id=785, view_id=1651)
        drafts_before = self._draft_rows(env)
        items_before = self._item_rows(env, draft["id"])
        for params in (
            {"target_key": target},
            {"target_model": "res.partner", "target_action_id": 785},
            {"target_key": target, "resume_only": True},
            {"target_model": "res.partner", "target_action_id": 785, "resume_only": True},
        ):
            result = BusinessConfigChangeSetOpenHandler(env).handle(payload={"params": {"role_key": "config_admin", **params}})
            self.assertTrue(result["ok"], result)
            self.assertEqual(result["data"]["id"], draft["id"], params)
            self.assertEqual(result["data"]["state"], "draft", params)
        self.assertEqual(self._draft_rows(env), drafts_before, "open created a second draft or rewrote one")
        self.assertEqual(self._item_rows(env, draft["id"]), items_before, "open rewrote the resumed draft content")

    def test_open_reports_created_credential_for_authored_drafts_only(self):
        """`created` is the only authorship credential; identity exclusion cannot recover it."""
        env = self._env(self.admin)
        target = self._designer_target("res.partner", 785, 1651)
        first = BusinessConfigChangeSetOpenHandler(env).handle(payload={"params": {"role_key": "config_admin"}})["data"]
        self.assertIs(first["created"], True, "a brand new draft must report created=True")
        self._designer_stage(env, first, target, action_id=785, view_id=1651)
        draft_rows_after_create = self._draft_rows(env)

        resumed = BusinessConfigChangeSetOpenHandler(env).handle(payload={"params": {
            "role_key": "config_admin", "target_key": target,
        }})["data"]
        self.assertEqual(resumed["id"], first["id"])
        self.assertIs(resumed["created"], False, "resuming an existing draft must not claim authorship")
        self.assertEqual(self._draft_rows(env), draft_rows_after_create, "resume must not create a second draft")

        miss = BusinessConfigChangeSetOpenHandler(env).handle(payload={"params": {
            "role_key": "config_admin", "target_key": self._designer_target("res.partner", 999, 999),
            "resume_only": True,
        }})
        self.assertIs(miss["data"]["change_set"], None)
        self.assertIs(miss["data"]["created"], False, "a resume_only miss must not report authorship")
        self.assertEqual(self._draft_rows(env), draft_rows_after_create, "resume_only miss must not create a draft")

        hit = BusinessConfigChangeSetOpenHandler(env).handle(payload={"params": {
            "role_key": "config_admin", "target_key": target, "resume_only": True,
        }})["data"]
        self.assertEqual(hit["id"], first["id"])
        self.assertIs(hit["created"], False)
        self.assertEqual(self._draft_rows(env), draft_rows_after_create)

    def test_fresh_open_reports_created_without_touching_the_previous_draft(self):
        env, first = self._open()
        target = self._designer_target("res.partner", 785, 1651)
        self._designer_stage(env, first, target, action_id=785, view_id=1651)
        before = self._draft_rows(env)
        items_before = self._item_rows(env, first["id"])
        second = BusinessConfigChangeSetOpenHandler(env).handle(payload={
            "params": {"role_key": "config_admin", "fresh": True, "name": "Fresh authored draft"},
        })["data"]
        self.assertIs(second["created"], True, "fresh open must report created=True")
        self.assertNotEqual(second["id"], first["id"])
        after = self._draft_rows(env)
        self.assertEqual(len(after), len(before) + 1, "fresh open must add exactly one draft")
        self.assertEqual(
            [row for row in after if row["id"] == first["id"]],
            [row for row in before if row["id"] == first["id"]],
            "fresh open must not mutate the previous draft",
        )
        self.assertEqual(self._item_rows(env, first["id"]), items_before, "fresh open rewrote the previous draft items")

    def test_same_action_different_view_keeps_separate_designer_drafts(self):
        env, first = self._open()
        first_target = self._designer_target("res.partner", 785, 1651)
        self._designer_stage(env, first, first_target, action_id=785, view_id=1651)
        second = BusinessConfigChangeSetOpenHandler(env).handle(payload={
            "params": {"role_key": "config_admin", "fresh": True, "name": "Independent designer draft"},
        })["data"]
        second_target = self._designer_target("res.partner", 785, 1652)
        self._designer_stage(env, second, second_target, action_id=785, view_id=1652)
        self.assertNotEqual(first["id"], second["id"])
        drafts_before = self._draft_rows(env)
        for target, expected in ((first_target, first["id"]), (second_target, second["id"])):
            result = BusinessConfigChangeSetOpenHandler(env).handle(payload={
                "params": {"role_key": "config_admin", "target_key": target, "resume_only": True},
            })
            self.assertEqual(result["data"]["id"], expected, target)
        # The model+action rule ignores the view, so it must resolve to the newest matching
        # draft instead of spawning a third one, and both drafts keep their own view item.
        scoped = BusinessConfigChangeSetOpenHandler(env).handle(payload={"params": {
            "role_key": "config_admin", "target_model": "res.partner", "target_action_id": 785, "resume_only": True,
        }})
        self.assertEqual(scoped["data"]["id"], second["id"])
        self.assertEqual(self._draft_rows(env), drafts_before)
        self.assertEqual([row["target_key"] for row in self._item_rows(env, first["id"])], [first_target])
        self.assertEqual([row["target_key"] for row in self._item_rows(env, second["id"])], [second_target])

    def test_ready_designer_draft_is_resumed_without_state_mutation(self):
        env, draft = self._open()
        target = self._designer_target("res.partner", 785, 1651)
        self._designer_stage(env, draft, target, action_id=785, view_id=1651)
        validated = BusinessConfigChangeSetValidateHandler(env).handle(payload={
            "params": {"change_set_token": draft["token"], "role_key": "config_admin"},
        })
        self.assertTrue(validated["ok"], validated)
        record = env["ui.business.config.change.set"].sudo().browse(draft["id"])
        self.assertEqual(record.state, "ready")
        drafts_before = self._draft_rows(env)
        items_before = self._item_rows(env, draft["id"])
        for params in (
            {"target_key": target},
            {"target_model": "res.partner", "target_action_id": 785, "resume_only": True},
        ):
            result = BusinessConfigChangeSetOpenHandler(env).handle(payload={"params": {"role_key": "config_admin", **params}})
            self.assertEqual(result["data"]["id"], draft["id"], params)
            self.assertEqual(result["data"]["state"], "ready", params)
        record.invalidate_recordset(["state"])
        self.assertEqual(record.state, "ready", "open reset a ready draft back to draft")
        self.assertEqual(self._draft_rows(env), drafts_before)
        self.assertEqual(self._item_rows(env, draft["id"]), items_before)

    def test_published_version_change_blocks_stale_draft_stage_and_publish(self):
        """A newer publication must block the old draft even when it echoes served hashes."""
        env, change_set = self._open()
        # The published target must carry the same scope the designer stages against, or
        # the change set would be moving the configuration scope instead of editing it.
        view = env["ir.ui.view"].sudo().create({"name": "test.change.set.stale.version.form", "model": "res.partner", "type": "form"})
        action = env["ir.actions.act_window"].sudo().create({
            "name": "test.change.set.stale.version", "res_model": "res.partner", "view_mode": "form",
        })
        target = self._designer_target("res.partner", action.id, view.id)
        original_payload = self._payload("name")
        contract = env["ui.business.config.contract"].sudo().create({
            "name": target, "model": "res.partner", "view_type": "form",
            "role_key": False, "company_id": env.company.id, "action_id": action.id, "view_id": view.id,
            "contract_json": original_payload, "status": "published",
        })
        opened_definition = contract.definition_sha256
        opened_version = contract.version_no
        self._designer_stage(env, change_set, target, action_id=action.id, view_id=view.id,
                             current_definition_hash=opened_definition,
                             current_payload_hash=stable_payload_hash(original_payload))
        item = env["ui.business.config.change.set.item"].sudo().search([("change_set_id", "=", change_set["id"])])
        self.assertEqual(len(item), 1)
        item_baseline = (item.draft_payload, item.base_payload_hash, item.target_contract_id.id, item.base_version_no)
        validated = BusinessConfigChangeSetValidateHandler(env).handle(payload={
            "params": {"change_set_token": change_set["token"], "role_key": "config_admin"},
        })
        self.assertTrue(validated["ok"], validated)
        record = env["ui.business.config.change.set"].sudo().browse(change_set["id"])
        self.assertEqual(record.state, "ready")

        # Another administrator publishes a new version of the same target while this
        # draft is open: payload, definition and version all move.
        replacement = self._payload("email")
        contract.write({"contract_json": replacement})
        self.assertEqual(contract.version_no, opened_version + 1)
        self.assertNotEqual(contract.definition_sha256, opened_definition)

        # The serialized draft now serves the *live* payload hash. Reading it is exactly
        # what a resumed client does, so it must not be what protects the published
        # version: the definition and the stored item baseline must still refuse.
        served = BusinessConfigChangeSetGetHandler(env).handle(payload={
            "params": {"change_set_token": change_set["token"], "role_key": "config_admin"},
        })["data"]
        served_item = served["items"][0]
        self.assertEqual(served_item["current_payload_hash"], stable_payload_hash(replacement))
        self.assertEqual(served_item["current_version"], opened_version)
        for extra in (
            {"current_definition_hash": opened_definition, "current_payload_hash": served_item["current_payload_hash"]},
            {"current_payload_hash": served_item["current_payload_hash"]},
            {},
        ):
            result = BusinessConfigChangeSetStageHandler(env).handle(payload={"params": {
                "change_set_token": change_set["token"], "role_key": "config_admin", "config_type": "form",
                "target_key": target, "model": "res.partner", "view_type": "form",
                "action_id": action.id, "view_id": view.id,
                "draft_payload": self._payload("phone"), **extra,
            }})
            self.assertFalse(result["ok"], extra)
            self.assertEqual(result["code"], 409, extra)
            self.assertEqual(result["error"]["reason_code"], "STALE_CONFIG_DEFINITION", extra)

        # Not staged: the stored draft item is byte-identical and the batch stays ready.
        self.assertEqual(
            (item.draft_payload, item.base_payload_hash, item.target_contract_id.id, item.base_version_no),
            item_baseline,
        )
        self.assertEqual(record.state, "ready")

        # Not published: the newer version wins and no contract version row is appended.
        Version = env["ui.business.config.contract.version"].sudo()
        versions_before = Version.search_count([("contract_id", "=", contract.id)])
        published = BusinessConfigChangeSetPublishHandler(env).handle(payload={"params": {
            "change_set_token": change_set["token"], "role_key": "config_admin", "request_id": "stale-version-request",
        }})
        self.assertFalse(published["ok"], published)
        self.assertEqual(published["code"], 409)
        self.assertEqual(published["error"]["reason_code"], "CHANGE_SET_VERSION_CONFLICT")
        contract.invalidate_recordset(["contract_json", "version_no", "status", "definition_sha256"])
        self.assertEqual(contract.contract_json, replacement, "the stale draft overwrote the newer published version")
        self.assertEqual(contract.version_no, opened_version + 1)
        self.assertEqual(Version.search_count([("contract_id", "=", contract.id)]), versions_before)

        # Not rolled back and not superseded: the draft is still the owner's open work.
        rolled = BusinessConfigChangeSetRollbackHandler(env).handle(payload={"params": {
            "change_set_token": change_set["token"], "role_key": "config_admin", "request_id": "stale-version-rollback",
        }})
        self.assertFalse(rolled["ok"], rolled)
        self.assertEqual(rolled["error"]["reason_code"], "CHANGE_SET_NOT_PUBLISHED")
        record.invalidate_recordset(["state"])
        self.assertEqual(record.state, "ready")

    def test_resume_draft_is_target_scoped_and_missing_does_not_create(self):
        env, first = self._open()
        self._stage(env, first, "test.resume.first")
        second = BusinessConfigChangeSetOpenHandler(env).handle(payload={"params": {"role_key": "config_admin", "fresh": True}})["data"]
        self._stage(env, second, "test.resume.second")
        for ident, action_id in [(first["id"], 101), (second["id"], 102)]:
            env["ui.business.config.change.set.item"].sudo().search([("change_set_id", "=", ident)]).write({"action_id": action_id})
        scoped = BusinessConfigChangeSetOpenHandler(env).handle(payload={"params": {
            "role_key": "config_admin", "target_model": "res.partner", "target_action_id": 101, "resume_only": True,
        }})
        self.assertEqual(scoped["data"]["id"], first["id"])
        before = env["ui.business.config.change.set"].sudo().search_count([])
        for target, expected in [("test.resume.first", first["id"]), ("test.resume.second", second["id"])]:
            result = BusinessConfigChangeSetOpenHandler(env).handle(payload={"params": {
                "role_key": "config_admin", "target_key": target, "resume_only": True,
            }})
            self.assertEqual(result["data"]["id"], expected)
        missing = BusinessConfigChangeSetOpenHandler(env).handle(payload={"params": {
            "role_key": "config_admin", "target_key": "test.resume.missing", "resume_only": True,
        }})
        self.assertIsNone(missing["data"]["change_set"])
        other = BusinessConfigChangeSetOpenHandler(self._env(self.other_admin)).handle(payload={"params": {
            "role_key": "config_admin", "target_key": "test.resume.first", "resume_only": True,
        }})
        self.assertIsNone(other["data"]["change_set"])
        self.assertEqual(env["ui.business.config.change.set"].sudo().search_count([]), before)

    def test_owner_role_and_ordinary_user_isolation(self):
        env, change_set = self._open()
        fresh = BusinessConfigChangeSetOpenHandler(env).handle(payload={"params": {
            "role_key": "config_admin", "fresh": True, "name": "Independent designer draft",
        }})
        self.assertTrue(fresh["ok"], fresh)
        self.assertNotEqual(fresh["data"]["id"], change_set["id"])
        self.assertEqual(env["ui.business.config.change.set"].browse(change_set["id"]).state, "draft")
        with self.assertRaises(AccessError):
            BusinessConfigChangeSetGetHandler(self._env(self.ordinary)).handle(payload={"params": {"change_set_token": change_set["token"], "role_key": "config_admin"}})
        hidden = BusinessConfigChangeSetGetHandler(self._env(self.other_admin)).handle(payload={"params": {"change_set_token": change_set["token"], "role_key": "config_admin"}})
        self.assertEqual(hidden["code"], 404)
        change_set_record = env["ui.business.config.change.set"].browse(change_set["id"])
        env["ui.business.config.change.set.item"].sudo().create({
            "change_set_id": change_set_record.id, "config_type": "form", "target_key": "test.owner.rule",
            "model": "res.partner", "base_payload_hash": stable_payload_hash({}), "draft_payload": self._payload(),
        })
        other_env = self._env(self.other_admin)
        self.assertFalse(other_env["ui.business.config.change.set"].search([("id", "=", change_set_record.id)]))
        self.assertFalse(other_env["ui.business.config.change.set.item"].search([("change_set_id", "=", change_set_record.id)]))
        with self.assertRaises(ValidationError):
            self.env["ui.business.config.change.set"].sudo().browse(change_set["id"]).with_env(self._env(self.admin)).assert_owner_scope(role_key="platform_admin")

    def test_stage_rejects_stale_payload_hash(self):
        env, change_set = self._open()
        result = BusinessConfigChangeSetStageHandler(env).handle(payload={"params": {
            "change_set_token": change_set["token"], "role_key": "config_admin", "config_type": "form",
            "target_key": "test.change.set.stale", "model": "res.partner", "view_type": "form",
            "current_payload_hash": "stale", "draft_payload": self._payload(),
        }})
        self.assertFalse(result["ok"])
        self.assertEqual(result["code"], 409)
        self.assertEqual(result["error"]["reason_code"], "STALE_CONFIG_HASH")

    def test_resumed_draft_restages_with_served_payload_hash(self):
        env, change_set = self._open()
        payload = self._payload()
        contract = env["ui.business.config.contract"].sudo().create({
            "name": "test.change.set.roundtrip", "model": "res.partner", "view_type": "form",
            "role_key": False, "company_id": env.company.id,
            "contract_json": payload, "status": "published",
        })
        staged = BusinessConfigChangeSetStageHandler(env).handle(payload={"params": {
            "change_set_token": change_set["token"], "role_key": "config_admin", "config_type": "form",
            "target_key": contract.name, "model": "res.partner", "view_type": "form",
            "current_contract_id": contract.id, "current_payload_hash": stable_payload_hash(payload),
            "draft_payload": payload,
        }})
        self.assertTrue(staged["ok"], staged)
        served = staged["data"]["items"][0]["current_payload_hash"]
        self.assertEqual(served, stable_payload_hash(contract.contract_json))
        resumed = BusinessConfigChangeSetStageHandler(env).handle(payload={"params": {
            "change_set_token": change_set["token"], "role_key": "config_admin", "config_type": "form",
            "target_key": contract.name, "model": "res.partner", "view_type": "form",
            "current_contract_id": contract.id, "current_payload_hash": served,
            "draft_payload": payload,
        }})
        self.assertTrue(resumed["ok"], resumed)
        stale = BusinessConfigChangeSetStageHandler(env).handle(payload={"params": {
            "change_set_token": change_set["token"], "role_key": "config_admin", "config_type": "form",
            "target_key": contract.name, "model": "res.partner", "view_type": "form",
            "current_contract_id": contract.id, "current_payload_hash": "stale",
            "draft_payload": payload,
        }})
        self.assertFalse(stale["ok"], stale)
        self.assertEqual(stale["error"]["reason_code"], "STALE_CONFIG_HASH")

    def test_designer_stage_rejects_definition_changed_since_open(self):
        env, change_set = self._open()
        target = "test.change.set.designer.concurrency"
        contract = env["ui.business.config.contract"].sudo().create({
            "name": target, "model": "res.partner", "view_type": "form",
            "company_id": env.company.id, "role_key": False, "contract_json": self._payload(),
        })
        opened_hash = contract.definition_sha256
        contract.write({"priority": contract.priority + 1})
        params = {"change_set_token": change_set["token"], "role_key": "config_admin", "config_type": "form",
                  "target_key": target, "model": "res.partner", "view_type": "form", "draft_payload": self._payload()}
        for expected in (opened_hash, "absent"):
            result = BusinessConfigChangeSetStageHandler(env).handle(payload={"params": {
                **params, "current_definition_hash": expected,
            }})
            self.assertEqual(result["error"]["reason_code"], "STALE_CONFIG_DEFINITION", result)
        self.assertFalse(env["ui.business.config.change.set.item"].sudo().search([("change_set_id", "=", change_set["id"])]))
        result = BusinessConfigChangeSetStageHandler(env).handle(payload={"params": {
            **params, "current_definition_hash": contract.definition_sha256,
        }})
        self.assertTrue(result["ok"], result)

        # Reopening an old draft must not silently rebase it onto a new definition.
        original_items = result["data"]["items"]
        contract.write({"priority": contract.priority + 1})
        restaged = BusinessConfigChangeSetStageHandler(env).handle(payload={"params": {
            **params, "current_definition_hash": contract.definition_sha256,
        }})
        self.assertEqual(restaged["error"]["reason_code"], "STALE_CONFIG_DEFINITION", restaged)
        restored = BusinessConfigChangeSetGetHandler(env).handle(payload={"params": {
            "change_set_token": change_set["token"], "role_key": "config_admin",
        }})
        self.assertEqual(restored["data"]["items"], original_items)

    def test_preview_has_zero_formal_contract_or_version_writes(self):
        env, change_set = self._open()
        staged = self._stage(env, change_set, "test.change.set.preview")
        staged_context = staged["items"][0]["draft_payload"]["view_orchestration"]["context"]
        self.assertEqual(staged_context["source"], "smart_core.lowcode.business_config")
        self.assertEqual(staged_context["source_status"], "tenant_runtime")
        preview_item = env["ui.business.config.change.set.item"].sudo().search([
            ("change_set_id", "=", change_set["id"]),
        ])
        preview_item.write({
            "role_key": "config_admin",
            "draft_payload": {"view_orchestration": {
                "context": {"source": "smart_core.lowcode.business_config", "source_status": "tenant_runtime"},
                "views": {"form": {"fields": [{"name": "email", "visible": False}]}},
            }},
        })
        Contract = self.env["ui.business.config.contract"].sudo().with_context(active_test=False)
        Version = self.env["ui.business.config.contract.version"].sudo()
        before = (Contract.search_count([]), Version.search_count([]))
        result = BusinessConfigChangeSetPreviewHandler(env).handle(payload={"params": {
            "change_set_token": change_set["token"], "role_key": "config_admin", "device": "mobile",
        }})
        self.assertTrue(result["ok"], result)
        self.assertEqual(before, (Contract.search_count([]), Version.search_count([])))
        self.assertEqual(result["data"]["preview"]["device"], "mobile")
        self.assertEqual(result["data"]["preview"]["formal_contract_write_count"], 0)
        self.assertEqual(result["data"]["preview"]["formal_version_write_count"], 0)
        self.assertEqual(result["data"]["preview"]["formal_config_mutation_count"], 0)
        self.assertFalse(self.env["ui.business.config.mutation.audit"].sudo().search([
            ("trace_id", "=", result["data"]["preview"]["mutation_trace_id"]),
        ]))
        preview_env = env(context={
            **env.context,
            "business_config_preview_token": result["data"]["preview"]["token"],
            "business_config_preview_user_id": self.admin.id,
            "business_config_preview_role_key": "config_admin",
        })
        projected = preview_env["ui.business.config.contract"]._effective_view_orchestration_contracts(
            "res.partner", view_type="form", role_key="config_admin",
        )
        preview_projection = next(row for row in projected if str(row.name).startswith("preview:"))
        self.assertEqual(preview_projection.status, "preview")
        self.assertEqual(preview_projection.action_id, 0)
        self.assertEqual(preview_projection.view_id, 0)
        self.assertEqual(preview_projection.source_kind, "change_set_preview")
        data, _versions = PageAssembler(
            preview_env,
            preview_env["ir.model"].sudo().env,
        ).assemble_page_contract({"model": "res.partner", "view_types": ["form"]})
        applied = (((((data.get("governance") or {}).get("view_orchestration") or {}).get("views") or {}).get("form") or {}).get("business_config_contracts") or [])
        self.assertTrue(
            any(str(row.get("name") or "").startswith("preview:") for row in applied),
            applied,
        )
        summary = PageAssembler(preview_env, preview_env["ir.model"].sudo().env)._current_view_orchestration_config_summary(
            model="res.partner", view_type="form", action_id=0, view_id=0,
        )
        summary_preview = next(row for row in summary["items"] if row["name"] == preview_projection.name)
        self.assertEqual(summary_preview["status"], "preview")
        snapshot = BusinessConfigMutationAuditSnapshotHandler(env).handle()
        self.assertTrue(snapshot["ok"])
        self.assertIn("ui.business.config.contract", snapshot["data"]["formal_models"])

    def test_preview_projection_replaces_existing_contract_and_enforces_scope(self):
        expected_fields = {
            "id", "name", "contract_json", "view_type", "action_id", "view_id", "role_key",
            "priority", "version_no", "status", "source_kind",
        }
        self.assertEqual({field.name for field in dataclass_fields(ViewOrchestrationContractProjection)}, expected_fields)
        env, change_set = self._open()
        action = self.env["ir.actions.act_window"].sudo().create({
            "name": "Preview Projection Scope", "res_model": "res.partner", "view_mode": "form",
        })
        view = self.env["ir.ui.view"].sudo().search([("model", "=", "res.partner"), ("type", "=", "form")], limit=1)
        contract = self.env["ui.business.config.contract"].sudo().create({
            "name": "test.change.set.preview.existing", "model": "res.partner", "view_type": "form",
            "action_id": action.id, "view_id": view.id, "role_key": False,
            "company_id": self.env.company.id, "contract_json": self._payload("name"), "status": "published",
        })
        staged = BusinessConfigChangeSetStageHandler(env).handle(payload={"params": {
            "change_set_token": change_set["token"], "role_key": "config_admin", "config_type": "form",
            "target_key": contract.name, "model": "res.partner", "view_type": "form",
            "action_id": action.id, "view_id": view.id, "current_contract_id": contract.id,
            "draft_payload": self._payload("email"),
        }})
        self.assertTrue(staged["ok"], staged)
        preview = BusinessConfigChangeSetPreviewHandler(env).handle(payload={"params": {
            "change_set_token": change_set["token"], "role_key": "config_admin",
        }})
        self.assertTrue(preview["ok"], preview)

        def projections(target_env, *, action_value=action.id, view_value=view.id, role_value="config_admin"):
            return target_env["ui.business.config.contract"]._effective_view_orchestration_contracts(
                "res.partner", view_type="form", action_id=action_value, view_id=view_value, role_key=role_value,
            )

        context = {
            **env.context,
            "business_config_preview_token": preview["data"]["preview"]["token"],
            "business_config_preview_user_id": self.admin.id,
            "business_config_preview_role_key": "config_admin",
        }
        preview_env = env(context=context)
        matching = projections(preview_env)
        self.assertEqual(len([row for row in matching if row.source_kind == "change_set_preview"]), 1)
        self.assertFalse(any(row.id == contract.id for row in matching))
        self.assertFalse(any(row.source_kind == "change_set_preview" for row in projections(preview_env, action_value=action.id + 1)))
        wrong_role_env = env(context={
            **context, "business_config_preview_role_key": "platform_admin",
        })
        self.assertFalse(any(row.source_kind == "change_set_preview" for row in projections(wrong_role_env, role_value="platform_admin")))
        other_user_env = self._env(self.other_admin)(context={
            **context, "business_config_preview_user_id": self.other_admin.id,
        })
        self.assertFalse(any(row.source_kind == "change_set_preview" for row in projections(other_user_env)))

    def test_high_risk_operation_is_rejected_from_batch(self):
        env, change_set = self._open()
        result = BusinessConfigChangeSetStageHandler(env).handle(payload={"params": {
            "change_set_token": change_set["token"], "role_key": "config_admin",
            "config_type": "approval", "target_key": "test.high.risk", "model": "res.partner",
            "draft_payload": {"steps": []},
        }})
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"]["reason_code"], "HIGH_RISK_OPERATION_REQUIRED")

    def test_publish_detects_concurrent_contract_update(self):
        env, change_set = self._open()
        self._stage(env, change_set, "test.change.set.conflict")
        validated = BusinessConfigChangeSetValidateHandler(env).handle(payload={"params": {
            "change_set_token": change_set["token"], "role_key": "config_admin",
        }})
        self.assertEqual(validated["data"]["state"], "ready")
        item = self.env["ui.business.config.change.set.item"].sudo().search([
            ("change_set_id", "=", change_set["id"]),
        ], limit=1)
        contract = self.env["ui.business.config.contract"].sudo().create({
            "name": "test.change.set.conflict", "model": "res.partner", "view_type": "form",
            "company_id": self.env.company.id, "contract_json": self._payload("email"), "status": "published",
        })
        item.write({"target_contract_id": contract.id})
        result = BusinessConfigChangeSetPublishHandler(env).handle(payload={"params": {
            "change_set_token": change_set["token"], "role_key": "config_admin", "request_id": "conflict-batch",
        }})
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"]["reason_code"], "CHANGE_SET_VERSION_CONFLICT")

    def test_managed_mutation_and_definition_drift_protection(self):
        env, change_set = self._open()
        staged = self._stage(env, change_set, "test.change.set.definition")
        item = env["ui.business.config.change.set.item"].sudo().browse(staged["items"][0]["id"])
        with self.assertRaises(AccessError):
            item.with_env(env).write({"draft_payload": self._payload("email")})
        with self.assertRaises(AccessError):
            item.change_set_id.with_env(env).write({"state": "published"})
        params = {"change_set_token": change_set["token"], "role_key": "config_admin"}
        BusinessConfigChangeSetValidateHandler(env).handle(payload={"params": params})
        published = BusinessConfigChangeSetPublishHandler(env).handle(payload={"params": {
            **params, "request_id": "definition-publish",
        }})
        self.assertTrue(published["ok"], published)
        contract = item.target_contract_id
        original_payload = contract.contract_json
        contract.write({"priority": contract.priority + 1})
        self.assertEqual(contract.contract_json, original_payload)
        rollback = BusinessConfigChangeSetRollbackHandler(env).handle(payload={"params": {
            **params, "request_id": "definition-rollback",
        }})
        self.assertEqual(rollback["error"]["reason_code"], "CHANGE_SET_ROLLBACK_CONFLICT", rollback)
        global_config = env["ui.business.config.contract"].sudo().create({
            "name": "test.global.delete.protection", "model": "res.partner", "company_id": False,
            "contract_json": self._payload(),
        })
        with self.assertRaises(AccessError):
            global_config.with_env(env).unlink()

    def test_concurrent_empty_publish_rejects_stale_base_hash(self):
        env_a, change_set_a = self._open()
        env_b = self._env(self.other_admin)
        opened_b = BusinessConfigChangeSetOpenHandler(env_b).handle(payload={"params": {"role_key": "config_admin"}})
        self.assertTrue(opened_b["ok"], opened_b)
        change_set_b = opened_b["data"]
        original = {"view_orchestration": {"views": {"tree": {"columns": [{"name": "name"}]}}}}
        contract = self.env["ui.business.config.contract"].sudo().create({
            "name": "test.change.set.concurrent.empty", "model": "res.partner", "view_type": "tree",
            "role_key": "config_admin", "company_id": self.env.company.id,
            "contract_json": original, "status": "published",
        })
        empty = {"view_orchestration": {"views": {"tree": {"columns": []}}}}
        for target_env, change_set in ((env_a, change_set_a), (env_b, change_set_b)):
            staged = BusinessConfigChangeSetStageHandler(target_env).handle(payload={"params": {
                "change_set_token": change_set["token"], "role_key": "config_admin", "config_type": "list",
                "target_key": contract.name, "model": "res.partner", "view_type": "tree",
                "current_contract_id": contract.id, "current_payload_hash": stable_payload_hash(original),
                "draft_payload": empty,
            }})
            self.assertTrue(staged["ok"], staged)
            validated = BusinessConfigChangeSetValidateHandler(target_env).handle(payload={"params": {
                "change_set_token": change_set["token"], "role_key": "config_admin",
            }})
            self.assertEqual(validated["data"]["state"], "ready", validated)
        published = BusinessConfigChangeSetPublishHandler(env_a).handle(payload={"params": {
            "change_set_token": change_set_a["token"], "role_key": "config_admin", "request_id": "empty-concurrent-a",
        }})
        self.assertTrue(published["ok"], published)
        stale = BusinessConfigChangeSetPublishHandler(env_b).handle(payload={"params": {
            "change_set_token": change_set_b["token"], "role_key": "config_admin", "request_id": "empty-concurrent-b",
        }})
        self.assertFalse(stale["ok"], stale)
        self.assertEqual(stale["code"], 409)
        self.assertEqual(stale["error"]["reason_code"], "CHANGE_SET_VERSION_CONFLICT")

    def test_publish_is_idempotent_and_batch_rollback_reverses_new_contracts(self):
        env, change_set = self._open()
        for suffix in ("one", "two"):
            self._stage(env, change_set, f"test.change.set.success.{suffix}")
        validated = BusinessConfigChangeSetValidateHandler(env).handle(payload={"params": {
            "change_set_token": change_set["token"], "role_key": "config_admin",
        }})
        self.assertEqual(validated["data"]["state"], "ready")
        params = {"change_set_token": change_set["token"], "role_key": "config_admin", "request_id": "successful-batch"}
        published = BusinessConfigChangeSetPublishHandler(env).handle(payload={"params": params})
        repeated = BusinessConfigChangeSetPublishHandler(env).handle(payload={"params": params})
        self.assertTrue(published["ok"], published)
        self.assertEqual(repeated["data"]["id"], published["data"]["id"])
        Contract = self.env["ui.business.config.contract"].sudo().with_context(active_test=False)
        contracts = Contract.search([("name", "like", "test.change.set.success.%")])
        self.assertEqual(len(contracts), 2)
        rolled_back = BusinessConfigChangeSetRollbackHandler(env).handle(payload={"params": {
            "change_set_token": change_set["token"], "role_key": "config_admin", "request_id": "rollback-successful-batch",
        }})
        self.assertTrue(rolled_back["ok"], rolled_back)
        self.assertNotEqual(rolled_back["data"]["id"], published["data"]["id"])
        self.assertFalse(contracts.exists().filtered("active"))
        env, reopened = self._open()
        target = contracts[0]
        self._stage(env, reopened, target.name)
        BusinessConfigChangeSetValidateHandler(env).handle(payload={"params": {
            "change_set_token": reopened["token"], "role_key": "config_admin",
        }})
        republished = BusinessConfigChangeSetPublishHandler(env).handle(payload={"params": {
            "change_set_token": reopened["token"], "role_key": "config_admin", "request_id": "republish-after-default",
        }})
        self.assertTrue(republished["ok"], republished)
        self.assertTrue(target.active)
        self.assertEqual(Contract.search_count([("name", "=", target.name)]), 1)

    def test_explicit_empty_list_search_payloads_publish_and_rollback(self):
        env, change_set = self._open()
        Contract = self.env["ui.business.config.contract"].sudo()
        original_list = {"view_orchestration": {"views": {"tree": {"columns": [{"name": "name"}]}}}}
        original_search = {"view_orchestration": {"views": {"search": {
            "filters": [{"name": "name"}], "group_by": [{"name": "company_id"}],
        }}}}
        original_pivot = {"view_orchestration": {"views": {"pivot": {
            "measures": [{"name": "id"}], "dimensions": [{"name": "company_id"}],
        }}}}
        original_graph = {"view_orchestration": {"views": {"graph": {
            "measures": [{"name": "id"}], "dimensions": [{"name": "company_id"}], "type": "bar",
        }}}}
        list_contract = Contract.create({
            "name": "test.change.set.empty.list", "model": "res.partner", "view_type": "tree",
            "role_key": "config_admin", "company_id": self.env.company.id, "contract_json": original_list, "status": "published",
        })
        search_contract = Contract.create({
            "name": "test.change.set.empty.search", "model": "res.partner", "view_type": "search",
            "role_key": "config_admin", "company_id": self.env.company.id, "contract_json": original_search, "status": "published",
        })
        pivot_contract = Contract.create({
            "name": "test.change.set.empty.pivot", "model": "res.partner", "view_type": "pivot",
            "role_key": "config_admin", "company_id": self.env.company.id, "contract_json": original_pivot, "status": "published",
        })
        graph_contract = Contract.create({
            "name": "test.change.set.empty.graph", "model": "res.partner", "view_type": "graph",
            "role_key": "config_admin", "company_id": self.env.company.id, "contract_json": original_graph, "status": "published",
        })
        empty_payloads = (
            ("list", "tree", list_contract, {"view_orchestration": {"views": {"tree": {"columns": []}}}}),
            ("search", "search", search_contract, {"view_orchestration": {"views": {"search": {"filters": [], "group_by": []}}}}),
            ("analysis", "pivot", pivot_contract, {"view_orchestration": {"views": {"pivot": {"measures": [], "dimensions": []}}}}),
            ("analysis", "graph", graph_contract, {"view_orchestration": {"views": {"graph": {"measures": [], "dimensions": [], "type": "bar"}}}}),
        )
        for config_type, view_type, contract, draft_payload in empty_payloads:
            staged = BusinessConfigChangeSetStageHandler(env).handle(payload={"params": {
                "change_set_token": change_set["token"], "role_key": "config_admin",
                "config_type": config_type, "target_key": contract.name, "model": "res.partner",
                "view_type": view_type, "current_contract_id": contract.id, "draft_payload": draft_payload,
            }})
            self.assertTrue(staged["ok"], staged)
        validated = BusinessConfigChangeSetValidateHandler(env).handle(payload={"params": {
            "change_set_token": change_set["token"], "role_key": "config_admin",
        }})
        self.assertEqual(validated["data"]["state"], "ready", validated)
        published = BusinessConfigChangeSetPublishHandler(env).handle(payload={"params": {
            "change_set_token": change_set["token"], "role_key": "config_admin", "request_id": "empty-config-publish",
        }})
        self.assertTrue(published["ok"], published)
        self.assertTrue(published["data"]["publish_result"]["ok"])
        list_contract.invalidate_recordset(["contract_json"])
        search_contract.invalidate_recordset(["contract_json"])
        pivot_contract.invalidate_recordset(["contract_json"])
        graph_contract.invalidate_recordset(["contract_json"])
        self.assertEqual(list_contract.contract_json["view_orchestration"]["views"]["tree"]["columns"], [])
        self.assertEqual(search_contract.contract_json["view_orchestration"]["views"]["search"]["filters"], [])
        self.assertEqual(search_contract.contract_json["view_orchestration"]["views"]["search"]["group_by"], [])
        self.assertEqual(pivot_contract.contract_json["view_orchestration"]["views"]["pivot"]["measures"], [])
        self.assertEqual(pivot_contract.contract_json["view_orchestration"]["views"]["pivot"]["dimensions"], [])
        self.assertEqual(graph_contract.contract_json["view_orchestration"]["views"]["graph"]["measures"], [])
        self.assertEqual(graph_contract.contract_json["view_orchestration"]["views"]["graph"]["dimensions"], [])
        version_count = self.env["ui.business.config.contract.version"].sudo().search_count([
            ("contract_id", "in", [list_contract.id, search_contract.id, pivot_contract.id, graph_contract.id]),
        ])
        for _index in range(2):
            list_audit = self._audit(
                BusinessConfigListSearchAuditHandler, env, model="res.partner", role_key="config_admin",
            )
            analysis_audit = self._audit(
                BusinessConfigAnalysisAuditHandler, env, model="res.partner", role_key="config_admin",
            )
            self.assertTrue(list_audit["has_business_list_config"])
            self.assertTrue(list_audit["has_business_search_config"])
            self.assertEqual(list_audit["business_config_list_columns"], [])
            self.assertEqual(list_audit["business_config_search_filters"], [])
            self.assertEqual(list_audit["business_config_search_group_by"], [])
            self.assertTrue(analysis_audit["has_business_pivot_config"])
            self.assertTrue(analysis_audit["has_business_graph_config"])
            self.assertEqual(analysis_audit["pivot_measures"], [])
            self.assertEqual(analysis_audit["pivot_dimensions"], [])
            self.assertEqual(analysis_audit["graph_measures"], [])
            self.assertEqual(analysis_audit["graph_dimensions"], [])
        self.assertEqual(version_count, self.env["ui.business.config.contract.version"].sudo().search_count([
            ("contract_id", "in", [list_contract.id, search_contract.id, pivot_contract.id, graph_contract.id]),
        ]))
        rolled_back = BusinessConfigChangeSetRollbackHandler(env).handle(payload={"params": {
            "change_set_token": change_set["token"], "role_key": "config_admin", "request_id": "empty-config-rollback",
        }})
        self.assertTrue(rolled_back["ok"], rolled_back)
        list_contract.invalidate_recordset(["contract_json"])
        search_contract.invalidate_recordset(["contract_json"])
        pivot_contract.invalidate_recordset(["contract_json"])
        graph_contract.invalidate_recordset(["contract_json"])
        self.assertEqual(list_contract.contract_json, original_list)
        self.assertEqual(search_contract.contract_json, original_search)
        self.assertEqual(pivot_contract.contract_json, original_pivot)
        self.assertEqual(graph_contract.contract_json, original_graph)

    def test_empty_contract_audit_scope_and_lifecycle_isolation(self):
        action = self.env["ir.actions.act_window"].sudo().create({
            "name": "Empty Contract Audit Scope", "res_model": "res.currency", "view_mode": "tree",
        })
        other_action = self.env["ir.actions.act_window"].sudo().create({
            "name": "Empty Contract Audit Other Scope", "res_model": "res.currency", "view_mode": "tree",
        })
        Contract = self.env["ui.business.config.contract"].sudo()
        empty = {"view_orchestration": {"views": {"tree": {"columns": []}}}}
        Contract.create({
            "name": "test.empty.audit.scope.published", "model": "res.currency", "view_type": "tree",
            "action_id": action.id, "role_key": "config_admin", "company_id": self.env.company.id,
            "contract_json": empty, "status": "published",
        })
        Contract.create({
            "name": "test.empty.audit.scope.draft", "model": "res.currency", "view_type": "tree",
            "action_id": other_action.id, "role_key": "config_admin", "company_id": self.env.company.id,
            "contract_json": empty, "status": "draft",
        })
        Contract.create({
            "name": "test.empty.audit.scope.inactive", "model": "res.currency", "view_type": "tree",
            "action_id": other_action.id, "role_key": "config_admin", "company_id": self.env.company.id,
            "contract_json": empty, "status": "published", "active": False,
        })
        matching = self._audit(
            BusinessConfigListSearchAuditHandler, self._env(self.admin),
            model="res.currency", action_id=action.id, role_key="config_admin",
        )
        wrong_action = self._audit(
            BusinessConfigListSearchAuditHandler, self._env(self.admin),
            model="res.currency", action_id=other_action.id, role_key="config_admin",
        )
        wrong_role = self._audit(
            BusinessConfigListSearchAuditHandler, self._env(self.admin),
            model="res.currency", action_id=action.id, role_key="platform_admin",
        )
        self.assertTrue(matching["has_business_list_config"])
        self.assertEqual(matching["business_config_list_columns"], [])
        self.assertFalse(wrong_action["has_business_list_config"])
        self.assertFalse(wrong_role["has_business_list_config"])

    def test_effective_contracts_require_actual_view_presence_and_keep_apply_order(self):
        Contract = self.env["ui.business.config.contract"].sudo().with_context(active_test=False)

        def create(name, *, view_type=False, views=None, role_key="presence_final", action_id=False, view_id=False,
                   company_id=None, status="published", active=True, source="", priority=100):
            context = {"source": source} if source else {"source_status": "product_release"}
            return Contract.create({
                "name": name,
                "model": "res.partner",
                "view_type": view_type,
                "action_id": action_id,
                "view_id": view_id,
                "role_key": role_key,
                "company_id": company_id or self.env.company.id,
                "status": status,
                "active": active,
                "priority": priority,
                "contract_json": {"view_orchestration": {"context": context, "views": views or {}}},
            })

        create("presence.form.tenant", views={"form": {"fields": []}}, source="smart_core.lowcode.business_config", priority=999)
        create("presence.tree.product", views={"tree": {"columns": []}}, priority=999)
        create("presence.tree.tenant", view_type="tree", views={"tree": {"columns": [{"name": "name"}]}},
               source="smart_core.lowcode.business_config", priority=1)
        create("presence.multi.product", views={"form": {}, "tree": {}, "search": {}})
        create("presence.search.only", views={"search": {"filters": []}})
        create("presence.pivot.only", views={"pivot": {"measures": []}})
        create("presence.graph.only", views={"graph": {"dimensions": []}})
        create("presence.draft.tree", view_type="tree", views={"tree": {}}, status="draft")
        create("presence.inactive.tree", view_type="tree", views={"tree": {}}, active=False)
        create("presence.wrong.role", view_type="tree", views={"tree": {}}, role_key="other_role")
        wrong_action = self.env["ir.actions.act_window"].create({"name": "Presence wrong action", "res_model": "res.partner"})
        create("presence.wrong.action", view_type="tree", views={"tree": {}}, action_id=wrong_action.id)
        wrong_view = self.env["ir.ui.view"].create({
            "name": "presence.wrong.view", "model": "res.partner", "type": "tree", "arch": "<tree><field name='name'/></tree>",
        })
        create("presence.wrong.view", view_type="tree", views={"tree": {}}, view_id=wrong_view.id)
        other_company = self.env["res.company"].create({"name": "Presence Other Company"})
        create("presence.wrong.company", view_type="tree", views={"tree": {}}, company_id=other_company.id)

        def names(view_type):
            return [item.name for item in Contract._effective_view_orchestration_contracts(
                "res.partner", view_type=view_type, role_key="presence_final",
            )]

        tree_names = names("tree")
        for excluded in (
            "presence.form.tenant", "presence.draft.tree", "presence.inactive.tree",
            "presence.wrong.role", "presence.wrong.action", "presence.wrong.view", "presence.wrong.company",
        ):
            self.assertNotIn(excluded, tree_names)
        self.assertLess(tree_names.index("presence.tree.product"), tree_names.index("presence.tree.tenant"))
        self.assertIn("presence.multi.product", tree_names)
        self.assertIn("presence.multi.product", names("form"))
        self.assertIn("presence.multi.product", names("search"))
        self.assertNotIn("presence.tree.tenant", names("search"))
        self.assertEqual([name for name in names("pivot") if name.startswith("presence.")], ["presence.pivot.only"])
        self.assertEqual([name for name in names("graph") if name.startswith("presence.")], ["presence.graph.only"])

    def test_form_only_generic_contract_does_not_hide_suggestions_or_write(self):
        env = self._env(self.admin)
        Contract = env["ui.business.config.contract"].sudo()
        Contract.create({
            "name": "presence.audit.form.only", "model": "res.country", "view_type": False,
            "company_id": env.company.id, "role_key": "presence_audit",
            "contract_json": {"view_orchestration": {"views": {"form": {"fields": []}}}},
            "status": "published",
        })
        before = BusinessConfigMutationAuditSnapshotHandler(env).handle()["data"]["count"]
        absent = self._audit(
            BusinessConfigListSearchAuditHandler, env, model="res.country", role_key="presence_audit",
        )
        after = BusinessConfigMutationAuditSnapshotHandler(env).handle()["data"]["count"]
        self.assertFalse(absent["has_business_list_config"])
        self.assertFalse(absent["has_business_search_config"])
        self.assertTrue(absent["suggested_list_columns"] or absent["suggested_search_filters"])
        self.assertEqual(before, after)

        Contract.create({
            "name": "presence.audit.empty.tree", "model": "res.country", "view_type": "tree",
            "company_id": env.company.id, "role_key": "presence_audit",
            "contract_json": {"view_orchestration": {"views": {"tree": {"columns": []}}}},
            "status": "published",
        })
        Contract.create({
            "name": "presence.audit.empty.search", "model": "res.country", "view_type": "search",
            "company_id": env.company.id, "role_key": "presence_audit",
            "contract_json": {"view_orchestration": {"views": {"search": {"filters": [], "group_by": []}}}},
            "status": "published",
        })
        explicit_empty = self._audit(
            BusinessConfigListSearchAuditHandler, env, model="res.country", role_key="presence_audit",
        )
        self.assertTrue(explicit_empty["has_business_list_config"])
        self.assertTrue(explicit_empty["has_business_search_config"])
        self.assertEqual(explicit_empty["business_config_list_columns"], [])
        self.assertEqual(explicit_empty["business_config_search_filters"], [])
        self.assertEqual(explicit_empty["business_config_search_group_by"], [])
        self.assertEqual(explicit_empty["suggested_list_columns"], [])
        self.assertEqual(explicit_empty["suggested_search_filters"], [])

    def test_expired_published_batch_remains_rollback_capable_and_idempotent(self):
        env, change_set = self._open()
        self._stage(env, change_set, "test.change.set.long.term.rollback")
        validated = BusinessConfigChangeSetValidateHandler(env).handle(payload={"params": {
            "change_set_token": change_set["token"], "role_key": "config_admin",
        }})
        self.assertEqual(validated["data"]["state"], "ready")
        published = BusinessConfigChangeSetPublishHandler(env).handle(payload={"params": {
            "change_set_token": change_set["token"], "role_key": "config_admin", "request_id": "long-term-publish",
        }})
        self.assertTrue(published["ok"], published)
        record = env["ui.business.config.change.set"].browse(change_set["id"])
        record.sudo().write({"expires_at": fields.Datetime.now() - timedelta(hours=1)})
        get_result = BusinessConfigChangeSetGetHandler(env).handle(payload={"params": {
            "change_set_token": change_set["token"], "role_key": "config_admin",
        }})
        self.assertEqual(get_result["data"]["state"], "published")
        other_user_result = BusinessConfigChangeSetRollbackHandler(self._env(self.other_admin)).handle(payload={"params": {
            "change_set_token": change_set["token"], "role_key": "config_admin", "request_id": "other-user-rollback",
        }})
        self.assertEqual(other_user_result["code"], 404)
        with self.assertRaises(ValidationError):
            BusinessConfigChangeSetRollbackHandler(env).handle(payload={"params": {
                "change_set_token": change_set["token"], "role_key": "platform_admin", "request_id": "other-role-rollback",
            }})
        other_company = self.env["res.company"].sudo().create({"name": "Change Set Isolation Company"})
        self.admin.sudo().write({"company_ids": [(4, other_company.id)]})
        other_company_env = self._env(self.admin)["res.users"].with_company(other_company).env
        other_company_result = BusinessConfigChangeSetRollbackHandler(other_company_env).handle(payload={"params": {
            "change_set_token": change_set["token"], "role_key": "config_admin", "request_id": "other-company-rollback",
        }})
        self.assertEqual(other_company_result["code"], 404)
        record.sudo().write({"database_name": "other_database"})
        database_result = BusinessConfigChangeSetRollbackHandler(env).handle(payload={"params": {
            "change_set_token": change_set["token"], "role_key": "config_admin", "request_id": "other-database-rollback",
        }})
        self.assertEqual(database_result["code"], 404)
        record.sudo().write({"database_name": self.env.cr.dbname})
        params = {"change_set_token": change_set["token"], "role_key": "config_admin", "request_id": "long-term-rollback"}
        first = BusinessConfigChangeSetRollbackHandler(env).handle(payload={"params": params})
        second = BusinessConfigChangeSetRollbackHandler(env).handle(payload={"params": params})
        self.assertTrue(first["ok"], first)
        self.assertEqual(second["data"]["id"], first["data"]["id"])
        self.assertEqual(self.env["ui.business.config.change.set"].sudo().search_count([
            ("publish_request_id", "=", "long-term-rollback"),
        ]), 1)

    def test_expired_draft_and_preview_are_rejected(self):
        env, change_set = self._open()
        self._stage(env, change_set, "test.change.set.expired.preview")
        record = env["ui.business.config.change.set"].browse(change_set["id"])
        record.sudo().write({"expires_at": fields.Datetime.now() - timedelta(minutes=1)})
        with self.assertRaises(ValidationError):
            record.assert_owner_scope(role_key="config_admin")
        record.sudo().write({"expires_at": fields.Datetime.now() + timedelta(hours=1)})
        preview = BusinessConfigChangeSetPreviewHandler(env).handle(payload={"params": {
            "change_set_token": change_set["token"], "role_key": "config_admin",
        }})
        self.assertTrue(preview["ok"], preview)
        record.sudo().write({"preview_expires_at": fields.Datetime.now() - timedelta(minutes=1)})
        preview_env = env(context={
            **env.context,
            "business_config_preview_token": preview["data"]["preview"]["token"],
            "business_config_preview_user_id": self.admin.id,
            "business_config_preview_role_key": "config_admin",
        })
        projected = preview_env["ui.business.config.contract"]._effective_view_orchestration_contracts(
            "res.partner", view_type="form", role_key="config_admin",
        )
        self.assertFalse(any(row.source_kind == "change_set_preview" for row in projected))

    def test_publish_failure_rolls_back_all_contract_items(self):
        env, change_set_data = self._open()
        change_set = self.env["ui.business.config.change.set"].sudo().browse(change_set_data["id"])
        Item = self.env["ui.business.config.change.set.item"].sudo()
        for suffix in ("one", "two"):
            Item.create({
                "change_set_id": change_set.id, "config_type": "form", "target_key": f"test.change.set.atomic.{suffix}",
                "model": "res.partner", "view_type": "form", "role_key": "config_admin",
                "base_payload_hash": stable_payload_hash({}), "draft_payload": self._payload(), "validation_result": {"ok": True},
            })
        change_set.write({"state": "ready"})
        original = BusinessConfigChangeSetPublishHandler._publish_contract_item
        calls = {"count": 0}

        def fail_second(handler, item):
            calls["count"] += 1
            if calls["count"] == 2:
                raise ValidationError("injected atomic failure")
            return original(handler, item)

        with patch.object(BusinessConfigChangeSetPublishHandler, "_publish_contract_item", new=fail_second):
            result = BusinessConfigChangeSetPublishHandler(env).handle(payload={"params": {
                "change_set_token": change_set.token, "role_key": "config_admin", "request_id": "atomic-failure-request",
            }})
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"]["reason_code"], "CHANGE_SET_ATOMIC_PUBLISH_FAILED")
        self.assertFalse(self.env["ui.business.config.contract"].sudo().search([("name", "like", "test.change.set.atomic.%")]))
