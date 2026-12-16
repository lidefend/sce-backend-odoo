# -*- coding: utf-8 -*-
"""Host-runnable lock on the relation-entry contract boundary.

``PageAssembler._build_relation_entry_for_field`` publishes the create capability
of a declared relation field.  A field the contract already declares readonly
must not advertise a create entry, otherwise the same payload is self
contradictory (viewer sees a "new" entry on a field it cannot edit).  The Odoo
module ``page_assembler`` is loaded with stubbed ``odoo`` modules, matching
``test_page_assembler_view_orchestration_versions.py``, so this lock runs without
a live Odoo runtime.
"""
from __future__ import annotations

import copy
import importlib.util
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[3]
MODULE_PATH = ROOT / "addons/smart_core/app_config_engine/services/assemblers/page_assembler.py"


def _install_module(name, **attrs):
    module = types.ModuleType(name)
    for key, value in attrs.items():
        setattr(module, key, value)
    sys.modules[name] = module
    return module


def _load_page_assembler():
    for name in list(sys.modules):
        if name == "odoo" or name.startswith("odoo."):
            sys.modules.pop(name, None)
    odoo = _install_module("odoo", _=lambda value: value)
    _install_module("odoo.exceptions", AccessError=type("AccessError", (Exception,), {}))
    _install_module("odoo.http", request=types.SimpleNamespace(env=None))
    odoo.http = sys.modules["odoo.http"]
    _install_module("odoo.addons")
    smart_core = _install_module("odoo.addons.smart_core")
    app_config = _install_module("odoo.addons.smart_core.app_config_engine")
    services = _install_module("odoo.addons.smart_core.app_config_engine.services")
    assemblers = _install_module("odoo.addons.smart_core.app_config_engine.services.assemblers")
    utils = _install_module("odoo.addons.smart_core.utils")
    smart_core.__path__ = [str(ROOT / "addons/smart_core")]
    app_config.__path__ = [str(ROOT / "addons/smart_core/app_config_engine")]
    services.__path__ = [str(ROOT / "addons/smart_core/app_config_engine/services")]
    assemblers.__path__ = [str(ROOT / "addons/smart_core/app_config_engine/services/assemblers")]
    utils.__path__ = [str(ROOT / "addons/smart_core/utils")]
    _install_module(
        "odoo.addons.smart_core.utils.delete_policy",
        resolve_unlink_policy=lambda *_args, **_kwargs: {},
        unlink_policy_for_model=lambda policies, model: dict(policies.get(model, {})),
        unlink_policy_map=lambda _env: {},
    )
    _install_module(
        "odoo.addons.smart_core.utils.extension_hooks",
        call_extension_hook_first=lambda *_args, **_kwargs: None,
    )
    _install_module(
        "odoo.addons.smart_core.app_config_engine.utils.misc",
        safe_eval=lambda value: value,
    )
    _install_module(
        "odoo.addons.smart_core.app_config_engine.utils.view_utils",
        extract_tree_columns_strict=lambda *_args, **_kwargs: ([], None),
        normalize_cols_safely=lambda value, *_args, **_kwargs: value,
    )
    module_name = "odoo.addons.smart_core.app_config_engine.services.assemblers.page_assembler"
    sys.modules.pop(module_name, None)
    spec = importlib.util.spec_from_file_location(module_name, MODULE_PATH)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    assert spec and spec.loader
    spec.loader.exec_module(module)
    return module.PageAssembler


class TestRelationEntryContract(unittest.TestCase):
    def setUp(self):
        assembler_cls = _load_page_assembler()
        self.assembler = assembler_cls.__new__(assembler_cls)
        self.assembler.env = {}

    def test_search_replay_field_is_bound_to_actor_cursor_and_model(self):
        from odoo.addons.smart_core.core.native_relation_search_scope import (
            relation_search_replay, relation_search_replay_field,
        )

        actor = types.SimpleNamespace(uid=17, su=False, cr=object())
        other_actor = types.SimpleNamespace(uid=18, su=False, cr=actor.cr)
        other_transaction = types.SimpleNamespace(uid=17, su=False, cr=object())
        elevated = types.SimpleNamespace(uid=17, su=True, cr=actor.cr)
        source = {"model": "x.master", "field": "partner_id"}
        self.assertIsNone(relation_search_replay_field(actor, "x.master"))
        with self.assertRaises(RuntimeError):
            with relation_search_replay(actor, source):
                self.assertEqual(relation_search_replay_field(actor, "x.master"), "partner_id")
                self.assertIsNone(relation_search_replay_field(actor, "x.other"))
                self.assertIsNone(relation_search_replay_field(other_actor, "x.master"))
                self.assertIsNone(relation_search_replay_field(other_transaction, "x.master"))
                self.assertIsNone(relation_search_replay_field(elevated, "x.master"))
                raise RuntimeError("restore request scope")
        self.assertIsNone(relation_search_replay_field(actor, "x.master"))

    def test_pilot_relation_facts_remain_bound_to_the_original_actor_environment(self):
        from odoo.addons.smart_core.core.native_view_parsed_cache import RequestScopedCarrier

        cursor = types.SimpleNamespace(closed=False)
        scope = {"allowed_company_ids": [7, 8], "current_project_id": 12}
        env = types.SimpleNamespace(uid=17, su=False, cr=cursor, context=scope)
        carrier = RequestScopedCarrier(env, reuse_relation_facts=True)
        model_access, inline_creates = carrier.relation_facts(env)
        model_access[("x.related", "read")] = True
        inline_creates[("x.related", True)] = {"enabled": True}
        for overrides in (
            {}, {"uid": 18}, {"su": True}, {"cr": types.SimpleNamespace(closed=False)},
            {"context": {**scope, "allowed_company_ids": [8, 7]}},
            {"context": {**scope, "current_project_id": 30}},
        ):
            other = types.SimpleNamespace(**{**vars(env), **overrides})
            self.assertIsNone(carrier.relation_facts(other))
        self.assertIsNone(RequestScopedCarrier(env).relation_facts(env))
        self.assertEqual(RequestScopedCarrier(env, reuse_relation_facts=True).relation_facts(env), ({}, {}))
        cursor.closed = True
        self.assertIsNone(carrier.relation_facts(env))
        carrier.close()
        self.assertEqual((model_access, inline_creates), ({}, {}))

    def test_relation_passes_reuse_target_acl_but_still_check_each_source_field(self):
        from odoo.addons.smart_core.core.native_view_parsed_cache import RequestScopedCarrier

        class Environment(dict):
            cr = types.SimpleNamespace(closed=False)
            uid = 17
            su = False
            user = types.SimpleNamespace(groups_id=types.SimpleNamespace(ids=[]))
            context = {"allowed_company_ids": [7]}

        field_names = ("first_id", "second_id")
        source = types.SimpleNamespace(
            _fields={name: types.SimpleNamespace(type="many2one", comodel_name="x.related") for name in field_names},
            check_field_access_rights=Mock(return_value=True),
        )
        target = types.SimpleNamespace(
            _rec_name="name",
            check_access_rights=Mock(side_effect=lambda op, **_kw: op != "unlink"),
            fields_get=Mock(return_value={"name": {"required": True}, "company_id": {"required": True}}),
            default_get=Mock(return_value={"company_id": 7}),
        )
        env = Environment({"x.master": source, "x.related": target, "ir.ui.menu": Mock(_visible_menu_ids=Mock(return_value=[]))})
        self.assembler.env = env
        self.assembler.include_relation_search_dialogs = False
        carrier = RequestScopedCarrier(env, reuse_relation_facts=True)
        declaration = {"fields": {name: {"type": "many2one", "relation": "x.related"} for name in field_names}, "views": {}}
        first, second = copy.deepcopy(declaration), copy.deepcopy(declaration)
        with patch.object(self.assembler, "_relation_open_authority", return_value=(set(), {})):
            self.assembler._inject_relation_entry_contract(first, "x.master", carrier=carrier)
            self.assembler._inject_relation_entry_contract(second, "x.master", carrier=carrier)
        self.assertEqual(first, second)
        self.assertEqual(target.check_access_rights.call_count, 4)
        self.assertEqual(source.check_field_access_rights.call_count, 4)
        target.default_get.assert_called_once_with(["company_id"])
        first["fields"]["first_id"]["relation_entry"]["inline_create"]["name_field"] = "changed"
        self.assertEqual(second["fields"]["first_id"]["relation_entry"]["inline_create"]["name_field"], "name")

    def test_relation_authority_does_not_memoize_acl_errors_or_partial_defaults(self):
        source = types.SimpleNamespace(
            _fields={"related_id": types.SimpleNamespace(type="many2one", comodel_name="x.related")},
            check_field_access_rights=Mock(return_value=True),
        )
        target = types.SimpleNamespace(
            _rec_name="name",
            check_access_rights=Mock(side_effect=[True, RuntimeError("read ACL unavailable"), True, True, True]),
            fields_get=Mock(return_value={"name": {"required": True}, "company_id": {"required": True}}),
            default_get=Mock(side_effect=[RuntimeError("defaults unavailable"), {"company_id": 7}, {}]),
        )
        self.assembler.env = {"x.master": source, "x.related": target}
        model_access = {}
        failed = self.assembler._native_relation_field_authority("x.master", "related_id", "x.related", model_access)
        self.assertEqual(failed["source_authority"]["target_access"], dict.fromkeys(("read", "create", "write", "unlink"), False))
        self.assertEqual(model_access, {("x.related", "read"): True})
        recovered = self.assembler._native_relation_field_authority("x.master", "related_id", "x.related", model_access)
        self.assertTrue(recovered["can_create"])

        inline_creates = {}
        base = {"model": "x.related", "can_read": True, "can_create": True}
        def inline(defaults=None):
            descriptor = {"relation": "x.related", "widget_options": {"relation_entry": {"default_vals": defaults or {}}}}
            return self.assembler._build_relation_entry_for_field(
                "related_id", descriptor, base, "x.master", model_access=model_access,
                inline_creates=inline_creates, include_search_dialog=False,
            )["inline_create"]

        self.assertFalse(inline()["enabled"])
        self.assertEqual(inline_creates, {})
        self.assertTrue(inline()["enabled"])
        self.assertTrue(inline()["enabled"])
        self.assertTrue(inline({"company_id": 7})["enabled"])
        self.assertEqual([item.args[0] for item in target.default_get.call_args_list], [["company_id"], ["company_id"], []])

    def test_inline_create_requests_only_acl_filtered_required_field_metadata(self):
        relation = types.SimpleNamespace(
            _rec_name="name",
            fields_get=Mock(return_value={"name": {"required": True}, "company_id": {"required": True}}),
            default_get=Mock(return_value={}),
        )
        self.assembler.env = {"res.partner": relation}

        missing_default = self.assembler._build_relation_inline_create_contract(
            "res.partner", can_read=True, can_create=True,
        )
        relation.fields_get.assert_called_once_with(attributes=["required"])
        relation.default_get.assert_called_once_with(["company_id"])
        self.assertEqual(missing_default["required_fields"], ["company_id"])
        self.assertFalse(missing_default["enabled"])

        relation.default_get.return_value = {"company_id": 14}
        with_default = self.assembler._build_relation_inline_create_contract(
            "res.partner", can_read=True, can_create=True,
        )
        self.assertTrue(with_default["enabled"])


    def test_relation_open_excludes_declared_web_surface_workspace_actions(self):
        module_name = "odoo.addons.smart_core.app_config_engine.services.assemblers.page_assembler"
        helper = sys.modules[module_name]._relation_action_is_record_open_form
        workspace = types.SimpleNamespace(
            context="{'sc_web_surface': 'enterprise_initialization'}")
        record_form = types.SimpleNamespace(context="{'create': False, 'delete': False}")
        self.assertFalse(helper(workspace))
        self.assertTrue(helper(record_form))
        self.assertTrue(helper(types.SimpleNamespace(context="")))


    def test_optional_company_relation_does_not_block_parent_form(self):
        properties = {
            "deferred_id": True,
            "explicitly_required_id": True,
            "business_relation_id": False,
        }
        self.assembler.env["x.record"] = types.SimpleNamespace(_fields={
            name: types.SimpleNamespace(type="many2one", company_dependent=company_dependent)
            for name, company_dependent in properties.items()
        })
        nodes = [{
            "type": "field", "name": name,
            "modifiers": {"required": name == "explicitly_required_id"},
            "fieldInfo": {"required": True},
        } for name in properties]
        data = {
            "fields": {name: {"required": True} for name in properties},
            "views": {"form": {"layout": nodes}},
            "field_groups": [{"name": "core", "fields": ["deferred_id"]}],
        }

        self.assembler._sync_visible_form_required_markers(data, model_name="x.record")

        self.assertFalse(data["fields"]["deferred_id"]["required"])
        self.assertFalse(nodes[0]["fieldInfo"]["required"])
        self.assertEqual({rule["field"] for rule in data["validation_rules"]},
                         {"explicitly_required_id", "business_relation_id"})
        data["fields"]["deferred_id"]["relation_entry"] = {"can_read": False, "model": "x.account"}
        self.assembler._apply_access_policy(data)
        self.assertEqual(data["access_policy"]["mode"], "degrade")

    def test_relation_open_projects_only_requested_models_and_preserves_published_order(self):
        module_name = "odoo.addons.smart_core.delivery.runtime_route_authority"
        entries = [
            {"menu_id": 0, "action_id": 1},
            {"menu_id": 8, "action_id": 2},
            {"menu_id": 9, "action_id": 3},
            {"menu_id": 10, "action_id": 4},
            {"menu_id": 11, "action_id": 5, "allowed": False},
        ]
        scoped_actions = [
            types.SimpleNamespace(id=1, res_model="x.related", views=[(11, "form")]),
            types.SimpleNamespace(id=3, res_model="x.related"),
            types.SimpleNamespace(id=4, res_model="x.related"),
        ]
        action_model = Mock()
        action_model.sudo.return_value = action_model
        action_model.with_context.return_value = action_model
        action_model.search.return_value = scoped_actions
        self.assembler.env = {"ir.actions.act_window": action_model}
        route_authority = types.ModuleType(module_name)
        route_authority.build_runtime_route_authority = Mock(return_value=entries)
        route_authority.iter_published_entries = iter
        with patch.dict(sys.modules, {module_name: route_authority}):
            pairs, choices = self.assembler._relation_open_authority(["x.related"])

        action_model.with_context.assert_called_once_with(active_test=False)
        action_model.search.assert_called_once_with([
            ("id", "in", [1, 2, 3, 4]),
            ("res_model", "in", ["x.related"]),
        ])
        self.assertEqual(pairs, {(0, 1), (8, 2), (9, 3), (10, 4)})
        self.assertEqual(choices, {"x.related": (9, scoped_actions[1])})

    def test_relation_map_loads_delete_policy_once_for_all_targets(self):
        class Env(dict):
            user = types.SimpleNamespace(groups_id=types.SimpleNamespace(ids=[]))

        env = Env()
        self.assembler.env = env
        self.assembler._relation_open_authority = Mock(return_value=(set(), {}))
        policies = {"x.first": {"allowed": True}, "x.second": {"allowed": False}}
        with patch.object(sys.modules[self.assembler.__module__], "unlink_policy_map", return_value=policies) as load:
            entries = self.assembler._build_relation_entry_map(["x.first", "x.second"])
        load.assert_called_once_with(env)
        self.assertEqual({model: entry["delete_policy"] for model, entry in entries.items()}, policies)

    def test_relation_map_reuses_native_action_metadata_only_for_equal_active_scope(self):
        module_name = "odoo.addons.smart_core.delivery.runtime_route_authority"
        route_authority = types.ModuleType(module_name)
        route_authority.build_runtime_route_authority = lambda env: [
            {"menu_id": 8, "action_id": 2}, {"menu_id": 9, "action_id": 1},
        ]
        route_authority.iter_published_entries = iter

        class Env(dict):
            user = types.SimpleNamespace(groups_id=types.SimpleNamespace(ids=[]))

        class Actions(list):
            @property
            def ids(self):
                return [action.id for action in self]

        all_actions = Actions([
            types.SimpleNamespace(id=1, res_model="x.related", view_mode="form"),
            types.SimpleNamespace(id=2, res_model="x.related", view_mode="form"),
        ])
        for active_field in (None, "active"):
            with self.subTest(active_field=active_field):
                action_model = Mock(_active_name=active_field, env=types.SimpleNamespace(context={}))
                action_model.sudo.return_value = action_model
                action_model.search.return_value = Actions(all_actions[:1]) if active_field else all_actions
                action_model.with_context.return_value.search.return_value = all_actions
                menu_model = Mock()
                menu_model._visible_menu_ids.return_value = {8, 9}
                menu_model.sudo.return_value.search.return_value.ids = []
                menu_model.browse.return_value.exists.return_value.sorted.return_value = []
                self.assembler.env = Env({"ir.actions.act_window": action_model, "ir.ui.menu": menu_model})
                with patch.dict(sys.modules, {module_name: route_authority}):
                    entry = self.assembler._build_relation_entry_map(["x.related"])["x.related"]
                action_model.search.assert_called_once_with([("res_model", "in", ["x.related"])])
                self.assertEqual((entry["menu_id"], entry["action_id"]), (8, 2))
                if active_field:
                    action_model.with_context.assert_called_once_with(active_test=False)
                else:
                    action_model.with_context.assert_not_called()

    def test_preference_projection_keeps_relation_denial_and_core_block(self):
        self.assembler.include_relation_search_dialogs = False
        self.assembler._build_relation_entry_map = lambda models: {
            model: {"model": model, "can_read": False, "can_create": False}
            for model in models
        }
        data = {"fields": {"parent_id": {"type": "many2one", "relation": "x.parent", "required": True}},
                "context": {}, "views": {}, "warnings": [], "degraded": False}
        with patch.object(self.assembler, '_build_relation_search_dialog_contract', side_effect=AssertionError('unused dialog')):
            self.assembler._inject_relation_entry_contract(data, 'x.child')
        self.assertFalse(data['fields']['parent_id']['relation_entry']['can_read'])
        self.assembler._apply_access_policy(data)
        self.assertEqual(data['access_policy']['mode'], 'block')
        self.assertEqual(data['access_policy']['reason_code'], 'RELATION_READ_FORBIDDEN_CORE')

    def test_preference_projection_preserves_hierarchy_dialog_dependency(self):
        self.assembler.include_relation_search_dialogs = False
        self.assembler._build_relation_entry_map = lambda models: {model: {"model": model, "can_read": True} for model in models}
        data = {"fields": {name: {"type": "many2one", "relation": 'x.' + name} for name in ('parent_id', 'other_id')},
                "context": {"hierarchy_levels": [{"field": "parent_id"}]}, "views": {}}
        with patch.object(self.assembler, '_build_relation_search_dialog_contract', return_value={'read_fields': ['id', 'code'], 'order': 'code asc'}) as build:
            self.assembler._inject_relation_entry_contract(data, 'x.child')
        self.assertEqual(build.call_count, 1)
        self.assertEqual(data['fields']['parent_id']['relation_entry']['search_dialog']['read_fields'], ['id', 'code'])
        self.assertNotIn('search_dialog', data['fields']['other_id']['relation_entry'])

    def test_full_projection_still_builds_dialogs_and_preserves_other_entry_values(self):
        descriptor = {'type': 'many2one', 'relation': 'x.parent'}
        # A readable target is exactly the case where the full projection publishes
        # search_dialog; dropping only that key must reproduce the narrow projection,
        # proving no other entry value is derived from the dialog payload.
        base = {'model': 'x.parent', 'can_read': True, 'can_create': False}
        full = self.assembler._build_relation_entry_for_field('parent_id', descriptor, base)
        narrow = self.assembler._build_relation_entry_for_field('parent_id', descriptor, base, include_search_dialog=False)
        full.pop('search_dialog')
        self.assertEqual(full, narrow)

    def test_relation_demand_declaration_classifies_sources_and_stages(self):
        data = {
            "fields": {
                "project_id": {"type": "many2one", "relation": "project.project"},
                "audit_user_id": {"type": "many2one", "relation": "res.users"},
                "amount": {"type": "float"},
            },
            "views": {"tree": {"type": "field", "name": "project_id"}},
            "context": {},
        }
        declaration = self.assembler._relation_demand_declaration(data, model_name="payment.request")
        # Only the rendered relation field requires popup content; the expansion-only
        # audit field still carries its permission and navigation facts.
        self.assertEqual(declaration["dialog_required_fields"], {"project_id"})
        self.assertEqual(declaration["targets"]["project_id"]["stages"],
                         ["permission", "navigation", "search_dialog"])
        self.assertEqual(declaration["targets"]["audit_user_id"]["stages"],
                         ["permission", "navigation"])
        self.assertIn("resolved_view_field", declaration["targets"]["project_id"]["sources"])
        self.assertIn("model_field_expansion", declaration["targets"]["audit_user_id"]["sources"])
        self.assertNotIn("resolved_view_field", declaration["targets"]["audit_user_id"]["sources"])
        self.assertNotIn("amount", declaration["targets"])
        self.assertEqual(declaration["sources"]["view_fields"], ["project_id"])

    def test_relation_demand_declaration_keeps_off_view_override_and_hierarchy(self):
        data = {
            "fields": {
                "override_only_id": {"type": "many2one", "relation": "x.override"},
                "hierarchy_only_id": {"type": "many2one", "relation": "x.hierarchy"},
                "expansion_only_id": {"type": "many2one", "relation": "x.audit"},
            },
            "views": {},
            "context": {"hierarchy_levels": [{"field": "hierarchy_only_id"}]},
        }
        declaration = self.assembler._relation_demand_declaration(
            data,
            model_name="x.child",
            layout_relation_overrides={"override_only_id": {"action_id": 5, "menu_id": 6}},
        )
        self.assertEqual(declaration["dialog_required_fields"],
                         {"override_only_id", "hierarchy_only_id"})
        self.assertEqual(declaration["targets"]["hierarchy_only_id"]["stages"],
                         ["permission", "navigation", "hierarchy_fact", "search_dialog"])
        self.assertIn("explicit_view_override",
                      declaration["targets"]["override_only_id"]["sources"])
        self.assertEqual(declaration["targets"]["expansion_only_id"]["stages"],
                         ["permission", "navigation"])

    def test_view_relation_field_materializes_one_search_dialog(self):
        self.assembler.include_relation_search_dialogs = True
        self.assembler._build_relation_entry_map = lambda models: {
            model: {"model": model, "can_read": True, "can_create": False} for model in models
        }
        data = {
            "fields": {
                "project_id": {"type": "many2one", "relation": "project.project"},
                "create_uid": {"type": "many2one", "relation": "res.users"},
            },
            "views": {"tree": {"type": "field", "name": "project_id"}},
            "context": {},
        }
        with patch.object(self.assembler, "_build_relation_search_dialog_contract",
                          return_value={"read_fields": ["id", "name"], "order": "name asc"}) as build:
            self.assembler._inject_relation_entry_contract(data, "payment.request")
        # one dialog for the rendered field; the off-view audit relation keeps facts only.
        self.assertEqual(build.call_count, 1)
        self.assertIn("search_dialog", data["fields"]["project_id"]["relation_entry"])
        off_view = data["fields"]["create_uid"]["relation_entry"]
        self.assertNotIn("search_dialog", off_view)
        self.assertTrue(off_view["can_read"])

    def test_request_reuses_completed_dialogs_in_the_original_environment_only(self):
        from odoo.addons.smart_core.core.native_view_parsed_cache import RequestScopedCarrier

        class Environment(dict):
            cr = types.SimpleNamespace(closed=False)
            uid = 17
            context = {"allowed_company_ids": [7]}

        self.assembler.env = Environment()
        self.assembler.include_relation_search_dialogs = True
        carrier = RequestScopedCarrier(self.assembler.env)
        base = {"can_read": True, "can_create": False}
        self.assembler._build_relation_entry_map = lambda models: {model: base for model in models}

        def project():
            data = {
                "fields": {"project_id": {"type": "many2one", "relation": "project.project"}},
                "views": {"form": {"type": "field", "name": "project_id"}},
            }
            self.assembler._inject_relation_entry_contract(data, "payment.request", carrier=carrier)
            return data["fields"]["project_id"]["relation_entry"]

        fallback = {"read_fields": [], "source_trace": {}}
        completed = {"read_fields": ["name"], "source_trace": {"view_orchestration": {"view_id": 8}}}
        with patch.object(self.assembler, "_build_relation_search_dialog_contract",
                          side_effect=[fallback, copy.deepcopy(completed), copy.deepcopy(completed)]) as build:
            self.assertEqual(project()["search_dialog"], fallback)
            first = project()["search_dialog"]
            first["read_fields"].append("name_from_other_occurrence")
            self.assertEqual(project()["search_dialog"], completed)
            self.assertEqual(build.call_count, 2)

            base["can_read"] = False
            self.assertNotIn("search_dialog", project())
            base["can_read"] = True
            self.assembler.env = Environment()
            self.assertEqual(project()["search_dialog"], completed)
            self.assertEqual(build.call_count, 3)

    def test_off_view_relation_field_never_builds_a_dialog(self):
        self.assembler.include_relation_search_dialogs = True
        self.assembler._build_relation_entry_map = lambda models: {
            model: {"model": model, "can_read": True, "can_create": True} for model in models
        }
        data = {
            "fields": {"create_uid": {"type": "many2one", "relation": "res.users"}},
            "views": {"tree": {"type": "field", "name": "project_id"}},
            "context": {},
        }
        with patch.object(self.assembler, "_build_relation_search_dialog_contract",
                          side_effect=AssertionError("off-view field must not build a dialog")):
            self.assembler._inject_relation_entry_contract(data, "payment.request")
        entry = data["fields"]["create_uid"]["relation_entry"]
        self.assertNotIn("search_dialog", entry)
        self.assertTrue(entry["can_read"])
        self.assertTrue(entry["can_create"])

    def test_unreadable_relation_target_never_publishes_a_dialog(self):
        self.assembler.include_relation_search_dialogs = True
        self.assembler._build_relation_entry_map = lambda models: {
            model: {"model": model, "can_read": False, "can_create": False} for model in models
        }
        data = {
            "fields": {"project_id": {"type": "many2one", "relation": "project.project"}},
            "views": {"tree": {"type": "field", "name": "project_id"}},
            "context": {},
        }
        with patch.object(self.assembler, "_build_relation_search_dialog_contract",
                          side_effect=AssertionError("unreadable target must not build a dialog")):
            self.assembler._inject_relation_entry_contract(data, "payment.request")
        entry = data["fields"]["project_id"]["relation_entry"]
        self.assertFalse(entry["can_read"])
        # No empty structure is substituted: the key is simply absent for the client.
        self.assertNotIn("search_dialog", entry)
        self.assertEqual(entry["reason_code"], "RELATION_READ_FORBIDDEN")

    def test_off_view_hierarchy_field_still_materializes_its_dialog(self):
        self.assembler.include_relation_search_dialogs = True
        self.assembler._build_relation_entry_map = lambda models: {
            model: {"model": model, "can_read": True, "can_create": False} for model in models
        }
        data = {
            "fields": {
                "project_id": {"type": "many2one", "relation": "project.project"},
                "parent_id": {"type": "many2one", "relation": "x.parent"},
            },
            "views": {"tree": {"type": "field", "name": "project_id"}},
            "context": {"hierarchy_levels": [{"field": "parent_id"}]},
        }
        with patch.object(self.assembler, "_build_relation_search_dialog_contract",
                          return_value={"read_fields": ["id", "code"], "order": "code asc"}) as build:
            self.assembler._inject_relation_entry_contract(data, "x.child")
        # The hierarchy level is not rendered in the tree, yet its dialog facts are
        # required by the level policy and must survive.
        self.assertEqual(build.call_count, 2)
        self.assertEqual(
            data["fields"]["parent_id"]["relation_entry"]["search_dialog"]["read_fields"],
            ["id", "code"],
        )

    def test_extract_dictionary_type_from_domain_list(self):
        result = self.assembler._extract_dictionary_type_from_domain([("type", "=", "project_type")])
        self.assertEqual(result, "project_type")

    def test_extract_dictionary_type_from_domain_string(self):
        result = self.assembler._extract_dictionary_type_from_domain("[('type','=','project_category')]")
        self.assertEqual(result, "project_category")

    def test_build_relation_entry_page_mode(self):
        descriptor = {"relation": "res.users", "domain": []}
        base_entry = {"model": "res.users", "action_id": 88, "menu_id": 9, "can_read": True, "can_create": True}
        from odoo.addons.smart_core.handlers import ui_contract_v2_authority

        self.assembler._relation_target_allows_create = lambda *_args: True
        with patch.object(ui_contract_v2_authority, "published_relation_create_scene_key", return_value="entry.test"):
            entry = self.assembler._build_relation_entry_for_field("manager_id", descriptor, base_entry)
        self.assertEqual(entry.get("create_mode"), "page")
        self.assertEqual(entry.get("default_vals"), {})
        self.assertTrue(entry.get("can_read"))
        self.assertEqual(entry.get("reason_code"), "PAGE_ENTRY_READY")

    def test_relation_contract_uses_native_field_target_and_access_metadata(self):
        child = types.SimpleNamespace(
            _fields={
                "parent_id": types.SimpleNamespace(
                    type="many2one",
                    comodel_name="x.parent",
                )
            },
            check_field_access_rights=lambda operation, names: True,
        )
        parent = types.SimpleNamespace(
            _rec_name="title",
            check_access_rights=lambda operation, raise_exception=False: True,
        )
        self.assembler.env = {"x.child": child, "x.parent": parent}
        entry = self.assembler._build_relation_entry_for_field(
            "parent_id",
            {"relation": "x.parent", "domain": []},
            {"model": "x.parent", "can_read": True, "can_create": True, "can_open": True},
            model_name="x.child",
            include_search_dialog=False,
        )
        self.assertEqual(entry["relation_model"], "x.parent")
        self.assertEqual(entry["display_field"], "title")
        self.assertTrue(entry["can_read"])
        self.assertTrue(entry["can_create"])
        self.assertTrue(entry["can_open"])
        authority = entry["source_authority"]
        self.assertEqual(authority["kind"], "odoo_native_relation")
        self.assertEqual(authority["display_field"], "title")
        self.assertTrue(authority["target_access"]["read"])
        self.assertEqual(authority["record_rule_policy"], "runtime_orm")

    def test_relation_contract_rejects_descriptor_model_mismatch(self):
        child = types.SimpleNamespace(
            _fields={
                "parent_id": types.SimpleNamespace(
                    type="many2one",
                    comodel_name="x.parent",
                )
            },
            check_field_access_rights=lambda operation, names: True,
        )
        parent = types.SimpleNamespace(
            _rec_name="name",
            check_access_rights=lambda operation, raise_exception=False: True,
        )
        self.assembler.env = {"x.child": child, "x.parent": parent}
        entry = self.assembler._build_relation_entry_for_field(
            "parent_id",
            {"relation": "x.wrong", "domain": []},
            {"model": "x.wrong", "can_read": True, "can_create": True, "can_open": True},
            model_name="x.child",
            include_search_dialog=False,
        )
        self.assertFalse(entry["can_read"])
        self.assertFalse(entry["can_create"])
        self.assertFalse(entry["can_open"])
        self.assertEqual(entry["reason_code"], "RELATION_FIELD_MODEL_MISMATCH")
        self.assertFalse(entry["inline_create"]["enabled"])

    def test_relation_contract_rejects_unreadable_native_field(self):
        child = types.SimpleNamespace(
            _fields={
                "parent_id": types.SimpleNamespace(
                    type="many2one",
                    comodel_name="x.parent",
                )
            },
            check_field_access_rights=lambda operation, names: False,
        )
        parent = types.SimpleNamespace(
            _rec_name="name",
            check_access_rights=lambda operation, raise_exception=False: True,
        )
        self.assembler.env = {"x.child": child, "x.parent": parent}
        entry = self.assembler._build_relation_entry_for_field(
            "parent_id",
            {"relation": "x.parent", "domain": []},
            {"model": "x.parent", "can_read": True, "can_create": True, "can_open": True},
            model_name="x.child",
            include_search_dialog=False,
        )
        self.assertFalse(entry["can_read"])
        self.assertFalse(entry["can_create"])
        self.assertFalse(entry["can_open"])
        self.assertEqual(entry["reason_code"], "RELATION_FIELD_READ_FORBIDDEN")

    def test_build_relation_entry_page_mode_for_dictionary_keeps_type_default(self):
        descriptor = {"relation": "sc.dictionary", "domain": "[('type','=','project_type')]"}
        base_entry = {"model": "sc.dictionary", "action_id": 101, "menu_id": 11, "can_read": True, "can_create": True}
        from odoo.addons.smart_core.handlers import ui_contract_v2_authority

        self.assembler._relation_target_allows_create = lambda *_args: True
        with patch.object(ui_contract_v2_authority, "published_relation_create_scene_key", return_value="entry.test"):
            entry = self.assembler._build_relation_entry_for_field("project_type_id", descriptor, base_entry)
        self.assertEqual(entry.get("create_mode"), "page")
        self.assertEqual(entry.get("default_vals", {}).get("type"), "project_type")
        self.assertTrue(entry.get("can_read"))
        self.assertEqual(entry.get("reason_code"), "PAGE_ENTRY_READY")

    def test_explicit_dialog_requires_published_scene_for_exact_native_pair(self):
        from odoo.addons.smart_core.delivery import runtime_route_authority
        from odoo.addons.smart_core.handlers import ui_contract_v2_authority

        descriptor = {
            "relation": "x.related",
            "widget_options": {
                "relation_entry": {"create_mode": "dialog", "action_id": 88, "menu_id": 9},
            },
        }
        base_entry = {"can_read": True, "can_create": True, "can_open": True, "action_id": 55, "menu_id": 6}
        self.assembler._relation_target_allows_create = lambda *_args: True
        self.assembler._relation_entry_authority_pair_error = lambda *_args: ""
        scene_key = "entry.x.related_menu"
        row = {"scene_key": scene_key, "action_id": 88, "menu_id": 9, "model": "x.related"}
        scenarios = (
            ("unpublished", [], False),
            ("wrong pair", [{**row, "action_id": 89}], False),
            ("ambiguous", [row, {**row, "action_id": 89}], False),
            ("contextual", [{**row, "context_requirements": {"id": True}}], False),
            ("published", [row], True),
        )
        for case, rows, allowed in scenarios:
            with self.subTest(case=case), patch.object(
                ui_contract_v2_authority, "native_relation_scene_key",
                side_effect=lambda _env, action, _menu: scene_key if action == 88 else "entry.x.open_menu",
            ), patch.object(
                runtime_route_authority, "published_route_authority", return_value={"primary_actions": rows},
            ):
                entry = self.assembler._build_relation_entry_for_field(
                    "relation_id", descriptor, base_entry, include_search_dialog=False,
                )
                self.assertIs(entry["can_create"], allowed)
                if allowed:
                    self.assertEqual(entry["create_mode"], "dialog")
                    self.assertEqual(entry["scene_key"], scene_key)
                else:
                    self.assertEqual(entry["create_mode"], "disabled")
                    self.assertEqual(entry["reason_code"], "RELATION_CREATE_SCENE_NOT_PUBLISHED")
                    self.assertTrue(entry["can_open"])
                    self.assertEqual(entry["action_id"], 55)
                    self.assertEqual(entry["menu_id"], 6)
                    self.assertEqual(entry["scene_key"], "entry.x.open_menu")

    def test_request_scene_index_preserves_raw_admission_and_ambiguity(self):
        from odoo.addons.smart_core.delivery import runtime_route_authority
        from odoo.addons.smart_core.handlers import ui_contract_v2_authority

        good = {"scene_key": "good", "action_id": 10, "menu_id": 2, "model": "x.related"}
        restricted = {**good, "scene_key": "restricted", "action_id": 11}
        ambiguous = {**good, "scene_key": "ambiguous", "action_id": 12}
        authority = {
            "primary_actions": [good, restricted, ambiguous],
            "contextual_actions": [
                {**restricted, "context_requirements": {"id": True}},
                {**ambiguous, "action_id": 13},
                {**good, "action_id": 14, "allowed": False},
            ],
        }
        keys = {10: "good", 11: "restricted", 12: "ambiguous"}
        request_rows = {}
        with patch.object(
            ui_contract_v2_authority, "native_relation_scene_key", side_effect=lambda _env, action, _menu: keys[action],
        ), patch.object(runtime_route_authority, "published_route_authority", return_value=authority) as load:
            for action, model, expected in (
                (10, "x.related", "good"), (11, "x.related", ""), (12, "x.related", ""), (10, "x.other", ""),
            ):
                result = ui_contract_v2_authority.published_relation_create_scene_key(
                    self.assembler.env, action, 2, model, scene_rows=request_rows,
                )
                self.assertEqual(result, expected)
            self.assertEqual(load.call_count, 1)

    def test_routed_create_checks_the_native_target_action_and_form(self):
        from odoo.addons.smart_core.app_config_engine.services.resolvers import action_resolver

        view = types.SimpleNamespace(with_context=lambda **_context: view)
        model = types.SimpleNamespace(check_access_rights=lambda *_args, **_kwargs: True)

        class Env(dict):
            uid = 7
            user = object()

        self.assembler.env = Env({"x.related": model, "app.view.config": view})
        scenarios = (
            ({"create": False}, "<form/>", False),
            ({"no_create": True}, "<form/>", False),
            ({}, '<form create="false"/>', False),
            ({}, '<form create="off"/>', False),
            ({}, '<form create="FALSE"/>', False),
            ({}, '<form create="no"/>', False),
            ({}, "<form/>", True),
        )
        for context, arch, allowed in scenarios:
            view._safe_get_view_data = lambda _model, _type: {"_arch_root": ElementTree.fromstring(arch)}
            resolver = types.SimpleNamespace(
                resolve_action=lambda **_kwargs: object(),
                drill_down_action=lambda _record: {"context": context},
            )
            with self.subTest(context=context, arch=arch), patch.object(
                action_resolver, "ActionResolver", return_value=resolver,
            ):
                self.assertIs(self.assembler._relation_target_allows_create("x.related", 88), allowed)

    def test_build_relation_entry_page_mode_readonly_when_create_forbidden(self):
        descriptor = {"relation": "sc.dictionary", "domain": "[('type','=','project_type')]"}
        base_entry = {"model": "sc.dictionary", "action_id": 101, "menu_id": 11, "can_read": True, "can_create": False}
        entry = self.assembler._build_relation_entry_for_field("project_type_id", descriptor, base_entry)
        self.assertEqual(entry.get("create_mode"), "page")
        self.assertEqual(entry.get("default_vals", {}).get("type"), "project_type")
        self.assertTrue(entry.get("can_read"))
        self.assertEqual(entry.get("reason_code"), "PAGE_ENTRY_READONLY")

    def test_build_relation_entry_readonly_field_does_not_publish_create(self):
        # A readonly field is not editable, so it must not advertise a create
        # capability even when the relation target has a page entry authority.
        descriptor = {
            "relation": "project.funding.baseline",
            "domain": [],
            "readonly": True,
        }
        base_entry = {
            "model": "project.funding.baseline",
            "action_id": 645,
            "menu_id": 559,
            "can_read": True,
            "can_create": True,
        }
        entry = self.assembler._build_relation_entry_for_field(
            "funding_baseline_id", descriptor, base_entry
        )
        self.assertFalse(entry.get("can_create"))
        self.assertEqual(entry.get("create_mode"), "page")
        self.assertEqual(entry.get("reason_code"), "PAGE_ENTRY_READONLY")
        self.assertFalse((entry.get("inline_create") or {}).get("enabled"))

    def test_one_readonly_occurrence_does_not_poison_another_field_occurrence(self):
        self.assembler.include_relation_search_dialogs = False
        self.assembler._build_relation_entry_map = lambda models: {
            model: {
                "model": model,
                "can_read": True,
                "can_create": True,
                "can_open": True,
            }
            for model in models
        }
        data = {
            "fields": {
                "project_id": {
                    "type": "many2one",
                    "relation": "project.project",
                }
            },
            "views": {
                "form": {
                    "layout": [{
                        "type": "group",
                        "children": [
                            {"type": "field", "name": "project_id"},
                            {
                                "type": "field",
                                "name": "project_id",
                                "readonly": True,
                            },
                        ],
                    }]
                }
            },
            "context": {},
        }
        self.assembler._inject_relation_entry_contract(data, "x.document")
        self.assertTrue(data["fields"]["project_id"]["relation_entry"]["can_create"])

    def test_build_relation_entry_quick_mode_for_dictionary(self):
        descriptor = {"relation": "sc.dictionary", "domain": "[('type','=','project_type')]"}
        base_entry = {"model": "sc.dictionary", "action_id": None, "menu_id": None, "can_read": True, "can_create": True}
        entry = self.assembler._build_relation_entry_for_field("project_type_id", descriptor, base_entry)
        self.assertEqual(entry.get("create_mode"), "quick", entry)
        self.assertEqual(entry.get("default_vals", {}).get("type"), "project_type")
        self.assertTrue(entry.get("can_read"))
        self.assertEqual(entry.get("reason_code"), "QUICK_CREATE_READY")

    def test_build_relation_entry_disabled_without_page_or_quick(self):
        descriptor = {"relation": "project.task", "domain": []}
        base_entry = {"model": "project.task", "action_id": None, "menu_id": None, "can_read": True, "can_create": True}
        entry = self.assembler._build_relation_entry_for_field("task_id", descriptor, base_entry)
        self.assertEqual(entry.get("create_mode"), "disabled")
        self.assertTrue(entry.get("can_read"))
        self.assertEqual(entry.get("reason_code"), "NO_CREATE_ENTRY")

    def test_self_relation_search_dialog_uses_model_display_metadata(self):
        for rec_name, label in [("name", "部门名称"), ("title", "合同标题")]:
            with self.subTest(rec_name=rec_name):
                requested = []
                def fields_get(names):
                    requested.extend(names)
                    return {rec_name: {"string": label, "type": "char"},
                            "display_name": {"string": "显示名称", "type": "char"}}
                self.assembler.env = {"x.self": types.SimpleNamespace(
                    _rec_name=rec_name, fields_get=fields_get)}
                dialog = self.assembler._build_relation_search_dialog_contract(
                    "x.self", model_name="x.self")
                self.assertEqual(dialog["source"], "self_relation_minimal_view")
                self.assertEqual(dialog["read_fields"], ["id", "display_name", rec_name])
                self.assertEqual(dialog["columns"], [{"name": rec_name, "label": label,
                    "type": "char", "widget": "char", "optional": ""}])
                self.assertEqual(requested, [rec_name, "display_name"])

    def test_build_relation_entry_dictionary_domain_hint_from_model_field(self):
        class _Model:
            _fields = {
                "project_type_id": types.SimpleNamespace(
                    type="many2one",
                    comodel_name="sc.dictionary",
                    domain=[("type", "=", "project_type")],
                )
            }
            check_field_access_rights = lambda self, operation, names: True

        dictionary = types.SimpleNamespace(
            _rec_name="name",
            check_access_rights=lambda operation, raise_exception=False: True,
        )

        self.assembler.env = {
            "project.project": _Model(),
            "sc.dictionary": dictionary,
        }
        descriptor = {"relation": "sc.dictionary", "domain": []}
        base_entry = {"model": "sc.dictionary", "action_id": None, "menu_id": None, "can_read": True, "can_create": True}
        entry = self.assembler._build_relation_entry_for_field(
            "project_type_id",
            descriptor,
            base_entry,
            model_name="project.project",
        )
        self.assertEqual(entry.get("create_mode"), "quick", entry)
        self.assertEqual(entry.get("default_vals", {}).get("type"), "project_type")

    def test_build_relation_entry_disabled_when_relation_read_forbidden(self):
        descriptor = {"relation": "sc.dictionary", "domain": "[('type','=','project_type')]"}
        base_entry = {"model": "sc.dictionary", "action_id": 101, "menu_id": 11, "can_read": False, "can_create": True}
        entry = self.assembler._build_relation_entry_for_field("project_type_id", descriptor, base_entry)
        self.assertEqual(entry.get("create_mode"), "disabled")
        self.assertFalse(entry.get("can_read"))
        self.assertEqual(entry.get("reason_code"), "RELATION_READ_FORBIDDEN")

    def test_apply_access_policy_blocks_when_core_relation_unreadable(self):
        data = {
            "fields": {
                "name": {"type": "char"},
                "project_type_id": {
                    "type": "many2one",
                    "relation": "sc.dictionary",
                    "relation_entry": {"can_read": False, "reason_code": "RELATION_READ_FORBIDDEN"},
                },
            },
            "field_groups": [
                {"name": "core", "fields": ["name", "project_type_id"]},
            ],
            "warnings": [],
            "degraded": False,
        }
        self.assembler._apply_access_policy(data, model_name="project.project")
        policy = data.get("access_policy") or {}
        self.assertEqual(policy.get("mode"), "block")
        self.assertEqual(policy.get("reason_code"), "RELATION_READ_FORBIDDEN_CORE")
        self.assertEqual(len(policy.get("blocked_fields") or []), 1)

    def test_apply_access_policy_degrades_when_non_core_relation_unreadable(self):
        data = {
            "fields": {
                "name": {"type": "char"},
                "project_type_id": {
                    "type": "many2one",
                    "relation": "sc.dictionary",
                    "relation_entry": {"can_read": False, "reason_code": "RELATION_READ_FORBIDDEN"},
                },
            },
            "field_groups": [
                {"name": "core", "fields": ["name"]},
            ],
            "warnings": [],
            "degraded": False,
        }
        self.assembler._apply_access_policy(data, model_name="project.project")
        policy = data.get("access_policy") or {}
        self.assertEqual(policy.get("mode"), "degrade")
        self.assertEqual(policy.get("reason_code"), "RELATION_READ_FORBIDDEN")
        self.assertEqual(len(policy.get("degraded_fields") or []), 1)

    def test_apply_access_policy_degrades_when_core_relation_targets_system_model(self):
        data = {
            "fields": {
                "name": {"type": "char"},
                "alias_model_id": {
                    "type": "many2one",
                    "relation": "ir.model",
                    "relation_entry": {"can_read": False, "reason_code": "RELATION_READ_FORBIDDEN"},
                },
            },
            "field_groups": [
                {"name": "core", "fields": ["name", "alias_model_id"]},
            ],
            "warnings": [],
            "degraded": False,
        }
        self.assembler._apply_access_policy(data, model_name="project.project")
        policy = data.get("access_policy") or {}
        self.assertEqual(policy.get("mode"), "degrade")
        self.assertEqual(policy.get("reason_code"), "RELATION_READ_FORBIDDEN")
        self.assertEqual(len(policy.get("blocked_fields") or []), 0)
        self.assertEqual(len(policy.get("degraded_fields") or []), 1)


if __name__ == "__main__":
    unittest.main()
