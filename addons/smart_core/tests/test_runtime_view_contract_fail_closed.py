# -*- coding: utf-8 -*-
import json
from unittest.mock import patch

from odoo import api
from odoo.exceptions import AccessError, ValidationError
from odoo.tests.common import TransactionCase, tagged
from odoo.addons.smart_core.app_config_engine.services.dispatchers.action_dispatcher import (
    ActionDispatcher,
)
from odoo.addons.smart_core.app_config_engine.services.assemblers.page_assembler import (
    PageAssembler,
)
from odoo.addons.smart_core.delivery import runtime_route_authority


def _route_authority(pairs):
    """A published route authority declaration for the current principal."""
    return {
        "primary_actions": [
            {"menu_id": menu_id, "action_id": action_id} for menu_id, action_id in pairs
        ],
    }


@tagged("post_install", "-at_install", "smart_core", "relation_entry_override")
class TestRelationEntryOverrideFailClosed(TransactionCase):
    def setUp(self):
        super().setUp()
        self.assembler = PageAssembler(
            self.env,
            self.env["ir.model"].sudo().env,
        )

    def test_consistent_form_occurrences_project_one_override(self):
        override = {"create_mode": "dialog", "action_id": 10, "menu_id": 20}
        views = {
            "form": {"children": [
                {"type": "field", "name": "project_id", "fieldInfo": {"widget_options": {"relation_entry": override}}},
                {"type": "field", "name": "project_id", "fieldInfo": {"widget_options": {"relation_entry": dict(override)}}},
            ]},
            "tree": {"children": [
                {"type": "field", "name": "project_id", "fieldInfo": {}},
            ]},
        }
        resolved, errors = self.assembler._relation_entry_overrides_from_views(views)
        self.assertEqual(resolved, {"project_id": override})
        self.assertEqual(errors, {})

    def test_field_without_override_keeps_generic_relation_path(self):
        resolved, errors = self.assembler._relation_entry_overrides_from_views({
            "form": {"children": [
                {"type": "field", "name": "partner_id", "fieldInfo": {}},
            ]},
        })
        self.assertEqual(resolved, {})
        self.assertEqual(errors, {})

    def test_conflicting_occurrences_fail_closed(self):
        views = {"form": {"children": [
            {"type": "field", "name": "project_id", "fieldInfo": {"widget_options": {"relation_entry": {"action_id": 10, "menu_id": 20}}}},
            {"type": "field", "name": "project_id", "fieldInfo": {"widget_options": {"relation_entry": {"action_id": 11, "menu_id": 20}}}},
        ]}}
        resolved, errors = self.assembler._relation_entry_overrides_from_views(views)
        self.assertEqual(resolved, {})
        self.assertEqual(errors["project_id"], "RELATION_ENTRY_OVERRIDE_OCCURRENCE_CONFLICT")

    def test_missing_or_half_pair_occurrence_fails_closed(self):
        missing = {"form": {"children": [
            {"type": "field", "name": "project_id", "fieldInfo": {"widget_options": {"relation_entry": {"action_id": 10, "menu_id": 20}}}},
            {"type": "field", "name": "project_id", "fieldInfo": {}},
        ]}}
        _, missing_errors = self.assembler._relation_entry_overrides_from_views(missing)
        self.assertEqual(missing_errors["project_id"], "RELATION_ENTRY_OVERRIDE_OCCURRENCE_CONFLICT")
        half_pair = {"form": {"children": [
            {"type": "field", "name": "project_id", "fieldInfo": {"widget_options": {"relation_entry": {"action_id": 10}}}},
        ]}}
        _, half_pair_errors = self.assembler._relation_entry_overrides_from_views(half_pair)
        self.assertEqual(
            half_pair_errors["project_id"],
            "RELATION_ENTRY_OVERRIDE_AUTHORITY_PAIR_INCOMPLETE",
        )
        invalid = {"form": {"children": [
            {"type": "field", "name": "project_id", "fieldInfo": {"widget_options": {"relation_entry": "invalid"}}},
        ]}}
        _, invalid_errors = self.assembler._relation_entry_overrides_from_views(invalid)
        self.assertEqual(
            invalid_errors["project_id"],
            "RELATION_ENTRY_OVERRIDE_INVALID",
        )

    def test_override_cannot_expand_runtime_create_acl(self):
        entry = self.assembler._build_relation_entry_for_field(
            "parent_id",
            {
                "relation": "res.partner",
                "widget_options": {"relation_entry": {"can_create": True}},
            },
            {
                "model": "res.partner",
                "action_id": None,
                "menu_id": None,
                "can_read": True,
                "can_create": False,
            },
        )
        self.assertFalse(entry["can_create"])
        self.assertEqual(entry["create_mode"], "disabled")

    def test_dialog_mode_requires_managed_action_menu_authority(self):
        entry = self.assembler._build_relation_entry_for_field(
            "parent_id",
            {
                "relation": "res.partner",
                "widget_options": {"relation_entry": {"create_mode": "dialog"}},
            },
            {
                "model": "res.partner",
                "action_id": None,
                "menu_id": None,
                "can_read": True,
                "can_create": True,
            },
        )
        self.assertEqual(entry["create_mode"], "disabled")
        self.assertEqual(
            entry["reason_code"],
            "RELATION_ENTRY_OVERRIDE_CREATE_MODE_AUTHORITY_REQUIRED",
        )

    def test_field_authority_is_projected_to_every_native_occurrence(self):
        views = {
            "form": {"children": [
                {"type": "field", "name": "project_id", "fieldInfo": {}},
                {"type": "group", "children": [
                    {"type": "field", "name": "project_id", "fieldInfo": {}},
                ]},
            ]},
        }
        entry = {
            "create_mode": "dialog",
            "action_id": 10,
            "menu_id": 20,
            "can_create": True,
        }
        self.assembler._project_relation_entries_into_views(
            views,
            {"project_id": entry},
        )
        first = views["form"]["children"][0]
        second = views["form"]["children"][1]["children"][0]
        self.assertEqual(first["relation_entry"], entry)
        self.assertEqual(first["fieldInfo"]["relation_entry"], entry)
        self.assertEqual(second["relation_entry"], entry)
        self.assertEqual(second["fieldInfo"]["relation_entry"], entry)

    def test_parent_relation_entries_and_overrides_stop_at_child_scope(self):
        nested = {"type": "field", "name": "project_id", "fieldInfo": {
            "relation_entry": {"model": "child.target"},
            "widget_options": {"relation_entry": {"action_id": 99}},
        }}
        root = {"type": "field", "name": "project_id", "fieldInfo": {}}
        views = {"form": {"layout": [root, {"type": "field", "name": "line_ids", "fieldInfo": {
            "subview": {"form": {"layout": [nested]}}
        }}]}}
        self.assembler._project_relation_entries_into_views(views, {"project_id": {"model": "parent.target"}})
        self.assertEqual(root["fieldInfo"]["relation_entry"]["model"], "parent.target")
        self.assertEqual(nested["fieldInfo"]["relation_entry"]["model"], "child.target")
        overrides, errors = self.assembler._relation_entry_overrides_from_views(views)
        self.assertEqual(overrides, {})
        self.assertEqual(errors, {})

    def test_embedded_field_uses_its_native_owner_without_default_child_form(self):
        subview = {"tree": {"columns": ["create_uid"]}}
        data = {"model": "res.partner", "fields": self.env["res.partner"].fields_get(["child_ids"]),
            "views": {"form": {"layout": [{"type": "field", "name": "child_ids", "fieldInfo": {
                "relation": "res.partner", "subview": subview,
            }}]}}}
        self.assembler._inject_relation_entry_contract(data, model_name="res.partner")
        descriptor = subview["fields"]["create_uid"]
        self.assertEqual(set(subview["fields"]), {"create_uid"})
        self.assertEqual(descriptor["type"], "many2one")
        self.assertTrue(descriptor["readonly"])
        self.assertEqual(descriptor["relationEntry"]["model"], "res.users")
        self.assertFalse(descriptor["relationEntry"]["can_create"])

    def test_embedded_occurrences_preserve_native_create_restrictions(self):
        rows = [
            {"name": "parent_id", "widget_options": {"no_create": True}},
            {"name": "parent_id", "modifiers": {"readonly": {"kind": "static", "value": True}}},
        ]
        subview = {"tree": {"columns": ["parent_id"], "column_occurrences": rows}}
        data = {"model": "res.partner", "fields": self.env["res.partner"].fields_get(["child_ids"]),
                "views": {"form": {"layout": [{"type": "field", "name": "child_ids",
                    "fieldInfo": {"relation": "res.partner", "subview": subview}}]}}}
        self.assertTrue(self.env["res.partner"].check_access_rights("create", raise_exception=False))
        self.assembler._inject_relation_entry_contract(data, model_name="res.partner")
        for row in rows:
            self.assertFalse(row["fieldDescriptor"]["relationEntry"]["can_create"])

    def test_child_projection_environment_matches_effective_context(self):
        observed = []
        original = PageAssembler._inject_relation_entry_contract
        def capture(assembler, data, **kwargs):
            observed.append((dict(assembler.env.context), data["context"], kwargs))
        with patch.object(PageAssembler, "_inject_relation_entry_contract", capture):
            self.assembler._project_embedded_child({"context": {"embedded_case": "child"}}, "res.partner")
        env_context, data_context, kwargs = observed[0]
        self.assertEqual(env_context, data_context)
        self.assertEqual(env_context["embedded_case"], "child")
        self.assertNotIn("request_context", kwargs)
        self.assertIs(PageAssembler._inject_relation_entry_contract, original)

    def test_native_context_can_defer_record_values_without_evaluating_them(self):
        from odoo.addons.smart_core.core.native_subview_descriptors import DeferredNativeContext
        result = self.assembler._resolve_embedded_context("{'default_company_id': parent.company_id}", {"model": "res.partner"})
        self.assertIsInstance(result, DeferredNativeContext)
        self.assertEqual(result.expression["dependencies"], ["parent.company_id"])
        self.assertEqual(result.expression["tree"]["kind"], "mapping")
        loaded = self.assembler._resolve_embedded_context("{'default_company_id': company_id}",
            {"model": "res.partner", "record": {"company_id": 7}})
        self.assertIsInstance(loaded, DeferredNativeContext)
        self.assertEqual(loaded.expression["dependencies"], ["company_id"])
        tax = self.assembler._resolve_embedded_context("{'append_type_to_tax_name': not parent.invoice_filter_type_domain, 'active_test': True}", {"model": "account.move.line"})
        self.assertIsInstance(tax, DeferredNativeContext)
        self.assertEqual(tax.expression["dependencies"], ["parent.invoice_filter_type_domain"])

    def test_deferred_context_chain_cannot_use_stale_static_context(self):
        from odoo.addons.smart_core.core.form_configuration_compiler import NativeCapabilityGap
        with self.assertRaises(NativeCapabilityGap) as caught:
            self.assembler._resolve_embedded_context("{'default_x': context.get('x')}",
                {"model": "res.partner", "context": {"x": 1}, "deferred_parent_context": True})
        self.assertEqual(caught.exception.code, "NATIVE_SUBVIEW_CONTEXT_CHAIN_GAP")

    def _restricted_relation_assembler(self):
        hidden_group = self.env["res.groups"].create({"name": "Hidden relation menu test"})
        user = self.env["res.users"].with_context(no_reset_password=True).create({
            "name": "Relation authority user",
            "login": "relation-authority-user",
            "groups_id": [(6, 0, [self.env.ref("base.group_user").id])],
        })
        user_env = api.Environment(self.env.cr, user.id, {})
        assembler = PageAssembler(user_env, self.env["ir.model"].sudo().env)
        return assembler, hidden_group

    def test_override_rejects_leaf_menu_below_inaccessible_parent(self):
        assembler, hidden_group = self._restricted_relation_assembler()
        action = self.env["ir.actions.act_window"].create({
            "name": "Restricted partner relation",
            "res_model": "res.partner",
            "view_mode": "tree,form",
        })
        parent = self.env["ir.ui.menu"].create({
            "name": "Restricted relation parent",
            "groups_id": [(6, 0, [hidden_group.id])],
        })
        child = self.env["ir.ui.menu"].create({
            "name": "Apparently open relation child",
            "parent_id": parent.id,
            "action": "ir.actions.act_window,%s" % action.id,
        })

        self.assertEqual(
            assembler._relation_entry_authority_pair_error(action.id, child.id, "res.partner"),
            "RELATION_ENTRY_OVERRIDE_AUTHORITY_DENIED",
        )

    def test_auto_discovery_uses_only_fully_visible_menu_chain(self):
        assembler, hidden_group = self._restricted_relation_assembler()
        hidden_action = self.env["ir.actions.act_window"].create({
            "name": "Hidden company relation",
            "res_model": "res.company",
            "view_mode": "tree,form",
        })
        hidden_parent = self.env["ir.ui.menu"].create({
            "name": "Hidden company parent",
            "groups_id": [(6, 0, [hidden_group.id])],
        })
        self.env["ir.ui.menu"].create({
            "name": "Hidden company child",
            "parent_id": hidden_parent.id,
            "action": "ir.actions.act_window,%s" % hidden_action.id,
        })

        entry = assembler._build_relation_entry_map(["res.company"])["res.company"]

        self.assertIsNone(entry["action_id"])
        self.assertIsNone(entry["menu_id"])
        self.assertFalse(entry["can_open"])
        self.assertEqual(entry["reason_code"], "NO_VISIBLE_ACTION")

    def test_published_visible_action_menu_pair_is_declared(self):
        assembler, _hidden_group = self._restricted_relation_assembler()
        action = self.env["ir.actions.act_window"].create({
            "name": "Visible partner relation",
            "res_model": "res.partner",
            "view_mode": "tree,form",
        })
        parent = self.env["ir.ui.menu"].create({
            "name": "Visible relation parent",
            "sequence": -100,
        })
        child = self.env["ir.ui.menu"].create({
            "name": "Visible relation child",
            "parent_id": parent.id,
            "sequence": -100,
            "action": "ir.actions.act_window,%s" % action.id,
        })

        self.assertEqual(
            assembler._relation_entry_authority_pair_error(action.id, child.id, "res.partner"),
            "",
        )
        with patch.object(
            runtime_route_authority,
            "build_runtime_route_authority",
            return_value=_route_authority([(child.id, action.id)]),
        ):
            entry = assembler._build_relation_entry_map(["res.partner"])["res.partner"]
        self.assertEqual(entry["action_id"], action.id)
        self.assertEqual(entry["menu_id"], child.id)
        self.assertTrue(entry["can_open"])

    def test_unpublished_visible_menu_is_not_declared_as_open(self):
        """A natively visible menu is not a publication answer."""
        assembler, _hidden_group = self._restricted_relation_assembler()
        action = self.env["ir.actions.act_window"].create({
            "name": "Unpublished partner relation",
            "res_model": "res.partner",
            "view_mode": "tree,form",
        })
        menu = self.env["ir.ui.menu"].create({
            "name": "Unpublished relation menu",
            "sequence": -100,
            "action": "ir.actions.act_window,%s" % action.id,
        })
        visible = {
            int(menu_id)
            for menu_id in assembler.env["ir.ui.menu"]._visible_menu_ids(debug=False)
        }
        self.assertIn(int(menu.id), visible)
        with patch.object(
            runtime_route_authority,
            "build_runtime_route_authority",
            return_value=_route_authority([(90001, 90002)]),
        ):
            entry = assembler._build_relation_entry_map(["res.partner"])["res.partner"]
        self.assertIsNone(entry["action_id"])
        self.assertIsNone(entry["menu_id"])
        self.assertFalse(entry["can_open"])
        self.assertEqual(entry["reason_code"], "RELATION_ENTRY_NOT_PUBLISHED")

    def test_unpublished_menu_falls_back_to_a_published_pair(self):
        assembler, _hidden_group = self._restricted_relation_assembler()
        native_action = self.env["ir.actions.act_window"].create({
            "name": "Native partner relation",
            "res_model": "res.partner",
            "view_mode": "tree,form",
        })
        self.env["ir.ui.menu"].create({
            "name": "Native relation menu",
            "sequence": -100,
            "action": "ir.actions.act_window,%s" % native_action.id,
        })
        published_action = self.env["ir.actions.act_window"].create({
            "name": "Published partner relation",
            "res_model": "res.partner",
            "view_mode": "tree,form",
        })
        with patch.object(
            runtime_route_authority,
            "build_runtime_route_authority",
            return_value=_route_authority([(700, published_action.id)]),
        ):
            entry = assembler._build_relation_entry_map(["res.partner"])["res.partner"]
        self.assertEqual(entry["action_id"], published_action.id)
        self.assertEqual(entry["menu_id"], 700)
        self.assertTrue(entry["can_open"])


@tagged("post_install", "-at_install", "smart_core", "runtime_view_contract")
class TestRuntimeViewContractFailClosed(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.view = cls.env["ir.ui.view"].create({
            "name": "runtime.contract.partner.tree",
            "model": "res.partner",
            "type": "tree",
            "arch": "<tree><field name='name' string='单位名称'/><field name='email' string='邮箱'/></tree>",
        })
        cls.action = cls.env["ir.actions.act_window"].create({
            "name": "Runtime contract partners",
            "res_model": "res.partner",
            "view_mode": "tree,form",
            "view_id": cls.view.id,
        })
        cls.Contract = cls.env["ui.business.config.contract"].sudo().with_context(active_test=False)

    def _payload(self, columns):
        return {"view_orchestration": {"views": {"tree": {"columns": columns}}}}

    def _sql_publish(self, record, payload):
        self.env.cr.execute(
            "UPDATE ui_business_config_contract SET active=true, status=%s, contract_json=%s WHERE id=%s",
            ["published", json.dumps(payload, ensure_ascii=False), record.id],
        )
        self.env.invalidate_all()
        return self.Contract.browse(record.id)

    def test_unreadable_target_denies_before_view_projection(self):
        user = self.env["res.users"].with_context(
            no_reset_password=True
        ).create({
            "name": "Runtime contract denied view user",
            "login": "runtime.contract.denied.view",
            "groups_id": [(6, 0, [self.env.ref("base.group_user").id])],
        })
        action = self.env.ref(
            "smart_construction_core.action_sc_material_product_template"
        )
        actor = api.Environment(self.env.cr, user.id, {})
        dispatcher = ActionDispatcher(actor, self.env["ir.model"].sudo().env)
        with self.assertRaisesRegex(
            AccessError,
            "当前用户无权读取该业务对象",
        ):
            dispatcher.dispatch({
                "subject": "action",
                "action_id": action.id,
            })

    def test_valid_action_subset_is_effective(self):
        record = self.Contract.create({
            "name": "runtime.contract.valid.subset",
            "model": "res.partner",
            "view_type": "tree",
            "action_id": self.action.id,
            "status": "published",
            "contract_json": self._payload([
                {"name": "name", "label": "单位名称"},
                {"name": "email", "label": "邮箱"},
            ]),
        })
        effective = self.Contract._effective_view_orchestration_contracts(
            "res.partner", view_type="tree", action_id=self.action.id,
        )
        self.assertIn(record.id, [row.id for row in effective])

    def test_unknown_or_transition_alias_is_rejected_atomically(self):
        record = self.Contract.create({
            "name": "runtime.contract.invalid.alias",
            "model": "res.partner",
            "view_type": "tree",
            "action_id": self.action.id,
            "active": False,
            "status": "draft",
            "contract_json": self._payload([{"name": "name", "label": "单位名称"}]),
        })
        record = self._sql_publish(record, self._payload([
            {"name": "name", "label": "单位名称"},
            {"name": "p1_visible_negative", "label": "过渡字段"},
        ]))
        validation = record._runtime_contract_validation(
            record, requested_view_type="tree", action_id=self.action.id, model_name="res.partner",
        )
        self.assertIn("historical_stale_alias", validation["reason_codes"])
        self.assertIn("runtime_unknown_columns", validation["reason_codes"])
        effective = self.Contract._effective_view_orchestration_contracts(
            "res.partner", view_type="tree", action_id=self.action.id,
        )
        self.assertNotIn(record.id, [row.id for row in effective])

    def test_known_nonmember_cannot_be_published_or_partially_applied(self):
        with self.assertRaises(ValidationError):
            self.Contract.create({
                "name": "runtime.contract.invalid.nonmember",
                "model": "res.partner",
                "view_type": "tree",
                "action_id": self.action.id,
                "status": "published",
                "contract_json": self._payload([
                    {"name": "name", "label": "单位名称"},
                    {"name": "phone", "label": "电话"},
                ]),
            })

    def test_global_contract_is_revalidated_for_each_action_authority(self):
        alternate_view = self.env["ir.ui.view"].create({
            "name": "runtime.contract.partner.alternate.tree",
            "model": "res.partner",
            "type": "tree",
            "arch": "<tree><field name='name' string='单位名称'/></tree>",
        })
        alternate_action = self.env["ir.actions.act_window"].create({
            "name": "Runtime contract alternate partners",
            "res_model": "res.partner",
            "view_mode": "tree,form",
            "view_id": alternate_view.id,
        })
        record = self.Contract.create({
            "name": "runtime.contract.global.action.revalidation",
            "model": "res.partner",
            "view_type": "tree",
            "status": "published",
            "contract_json": self._payload([
                {"name": "name", "label": "单位名称"},
                {"name": "email", "label": "邮箱"},
            ]),
        })
        accepted = self.Contract._effective_view_orchestration_contracts(
            "res.partner", view_type="tree", action_id=self.action.id,
        )
        rejected = self.Contract._effective_view_orchestration_contracts(
            "res.partner", view_type="tree", action_id=alternate_action.id,
        )
        self.assertIn(record.id, [row.id for row in accepted])
        self.assertNotIn(record.id, [row.id for row in rejected])
