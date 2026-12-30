# -*- coding: utf-8 -*-
import importlib.util
import sys
import types
import unittest
from unittest.mock import patch
from pathlib import Path


SMART_CORE_DIR = Path(__file__).resolve().parents[1]


def _load_module(module_name: str, path: Path):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


sys.modules.setdefault("odoo", types.ModuleType("odoo"))
sys.modules.setdefault("odoo.addons", types.ModuleType("odoo.addons"))
smart_core_pkg = sys.modules.setdefault("odoo.addons.smart_core", types.ModuleType("odoo.addons.smart_core"))
smart_core_pkg.__path__ = [str(SMART_CORE_DIR)]
core_pkg = sys.modules.setdefault("odoo.addons.smart_core.core", types.ModuleType("odoo.addons.smart_core.core"))
core_pkg.__path__ = [str(SMART_CORE_DIR / "core")]

navigation_entry_target = _load_module(
    "odoo.addons.smart_core.core.navigation_entry_target",
    SMART_CORE_DIR / "core" / "navigation_entry_target.py",
)


class TestNavigationEntryTarget(unittest.TestCase):
    def test_native_identity_precedes_same_model_scene(self):
        rows = [
            {"code": "company", "target": {"action_id": 10, "model": "res.company", "view_type": "form"}},
            {"code": "setup", "target": {"menu_xmlid": "test.setup", "action_id": 20, "model": "res.company", "view_type": "form"}},
        ]
        env = types.SimpleNamespace(ref=lambda xmlid, **kwargs: types.SimpleNamespace(id=30, _name="ir.ui.menu"))
        with patch.object(navigation_entry_target, "_load_scene_configs", return_value=rows):
            self.assertEqual(navigation_entry_target.resolve_scene_key(env, menu_id=30, action_id=20, model="res.company", view_modes=["form"]), "setup")
            self.assertEqual(navigation_entry_target.resolve_scene_key(env, action_id=20, model="res.company", view_modes=["form"]), "setup")
            self.assertEqual(navigation_entry_target.resolve_scene_key(env, action_id=99, model="res.company", view_modes=["form"]), "")
            self.assertEqual(navigation_entry_target.resolve_scene_key(env, menu_id=30, action_id=99, model="res.company", view_modes=["form"]), "")
            self.assertEqual(navigation_entry_target.resolve_scene_key(env, model="res.company", view_modes=["form"]), "company")

    def test_scene_entry_target_carries_native_refs(self):
        entry = navigation_entry_target.normalize_entry_target(
            scene_key="projects.list",
            menu_id=379,
            action_id=506,
            model="project.project",
            view_modes=["tree", "form"],
        )

        self.assertEqual(entry["type"], "scene")
        self.assertEqual(entry["scene_key"], "projects.list")
        self.assertEqual(entry["route"], "/s/projects.list")
        self.assertEqual(
            entry["compatibility_refs"],
            {
                "menu_id": 379,
                "action_id": 506,
                "model": "project.project",
                "view_modes": ["tree", "form"],
            },
        )

    def test_action_result_is_wrapped_as_compatibility_entry_target(self):
        action = navigation_entry_target.normalize_odoo_action_result(
            None,
            {
                "type": "ir.actions.act_window",
                "id": 601,
                "res_model": "res.partner",
                "view_mode": "tree,form",
            },
        )

        self.assertEqual(action["entry_target"]["type"], "compatibility")
        self.assertEqual(action["entry_target"]["route"], "/a/601")
        self.assertEqual(
            action["entry_target"]["compatibility_refs"],
            {
                "action_id": 601,
                "model": "res.partner",
                "view_modes": ["tree", "form"],
                "target_type": "action",
                "delivery_mode": "odoo_action_result",
            },
        )

    def test_action_result_carries_declared_native_scene_identity(self):
        action = navigation_entry_target.normalize_odoo_action_result(
            None,
            {
                "type": "ir.actions.act_window",
                "id": 965,
                "res_model": "res.company",
                "res_id": 1,
                "view_mode": "tree,form",
            },
            source_model="res.company",
            source_record_id=1,
            scene_key="entry.smart_core.action_sc_enterprise_company",
        )

        self.assertEqual(
            action["entry_target"]["scene_key"],
            "entry.smart_core.action_sc_enterprise_company",
        )

    def test_plain_business_result_does_not_invent_navigation(self):
        result = navigation_entry_target.normalize_odoo_action_result(
            None,
            {"warnings": {42: [{"reason_code": "ADVISORY"}]}},
            source_model="payment.request",
            source_record_id=42,
        )

        self.assertEqual(result, {"warnings": {42: [{"reason_code": "ADVISORY"}]}})
        self.assertNotIn("entry_target", result)
        self.assertNotIn("action_id", result)

    def test_record_entry_carries_formal_intent_and_current_user_write_authority(self):
        class _Model:
            def check_access_rights(self, mode, raise_exception=False):
                assert mode == "write"
                assert raise_exception is False
                return True

        class _Env(dict):
            def __getitem__(self, key):
                if key == "project.project":
                    return _Model()
                return super().__getitem__(key)

        action = navigation_entry_target.normalize_odoo_action_result(
            _Env(),
            {
                "type": "ir.actions.act_window",
                "res_model": "project.project",
                "res_id": 42,
                "view_mode": "form",
                "context": {"entry_intent": "handling"},
            },
        )

        self.assertEqual(
            action["entry_target"]["record_entry"],
            {
                "model": "project.project",
                "record_id": 42,
                "entry_intent": "handling",
                "model_write_authority": True,
            },
        )

    def test_record_entry_omits_unavailable_write_authority(self):
        entry = navigation_entry_target.normalize_entry_target(
            model="project.project",
            record_id=42,
            entry_intent="handling",
        )

        self.assertEqual(entry["record_entry"]["entry_intent"], "handling")
        self.assertNotIn("model_write_authority", entry["record_entry"])

    def test_explicit_entry_target_is_completed_without_using_legacy_route_as_authority(self):
        class _Model:
            def check_access_rights(self, mode, raise_exception=False):
                assert mode == "write"
                assert raise_exception is False
                return True

        action = navigation_entry_target.normalize_odoo_action_result(
            {"payment.request": _Model()},
            {
                "type": "ir.actions.act_window",
                "context": {"entry_intent": "handling"},
                "entry_target": {
                    "type": "compatibility",
                    "route": "/r/payment.request/100",
                    "record_entry": {"model": "payment.request", "record_id": 100},
                },
            },
        )

        self.assertEqual(
            action["entry_target"]["record_entry"],
            {
                "model": "payment.request",
                "record_id": 100,
                "entry_intent": "handling",
                "model_write_authority": True,
            },
        )

    def test_native_notification_defaults_and_invalid_declarations(self):
        raw = {"type": "ir.actions.client", "tag": "display_notification", "params": {"message": "Declared result"}}
        normalized = navigation_entry_target.normalize_odoo_action_result(None, raw)
        self.assertEqual(normalized["params"], {"message": "Declared result", "title": "", "type": "warning", "sticky": False})
        self.assertNotIn("entry_target", normalized)
        self.assertEqual(raw["params"], {"message": "Declared result"})
        for invalid in ({}, {"message": ""}, {"message": False}, {"message": "result", "type": "unknown"},
                        {"message": "result", "sticky": 1}, {"message": "result", "title": []}):
            with self.subTest(params=invalid), self.assertRaisesRegex(ValueError, "ACTION_NOTIFICATION_"):
                navigation_entry_target.normalize_odoo_action_result(None, {**raw, "params": invalid})

    def test_client_action_next_is_wrapped_and_promoted_to_entry_target(self):
        action = navigation_entry_target.normalize_odoo_action_result(
            None,
            {
                "type": "ir.actions.client",
                "tag": "display_notification",
                "params": {
                    "message": "ok",
                    "next": {
                        "type": "ir.actions.act_window",
                        "id": 77,
                        "res_model": "project.project",
                        "view_mode": "form",
                    },
                },
            },
        )

        self.assertEqual(action["entry_target"]["type"], "compatibility")
        self.assertEqual(action["entry_target"]["compatibility_refs"]["action_id"], 77)
        self.assertEqual(action["params"]["next"]["entry_target"], action["entry_target"])

    def test_plain_client_reload_does_not_invent_navigation_authority(self):
        action = navigation_entry_target.normalize_odoo_action_result(
            None,
            {"type": "ir.actions.client", "tag": "reload"},
            source_model="tender.bid",
            source_record_id=98,
        )

        self.assertEqual(action, {"type": "ir.actions.client", "tag": "reload"})
        self.assertNotIn("entry_target", action)
        self.assertNotIn("action_id", action)

    def test_modal_form_action_opens_create_form_without_source_record_leakage(self):
        action = navigation_entry_target.normalize_odoo_action_result(
            None,
            {
                "type": "ir.actions.act_window",
                "name": "Create target document",
                "res_model": "x.relation.wizard",
                "view_mode": "form",
                "target": "new",
                "context": {"default_source_id": 42},
            },
            source_model="x.source",
            source_record_id=42,
        )

        entry_target = action["entry_target"]
        self.assertEqual(entry_target["route"], "/f/x.relation.wizard/new")
        self.assertEqual(entry_target["compatibility_refs"]["model"], "x.relation.wizard")
        self.assertEqual(
            entry_target["presentation"],
            {
                "title": "Create target document",
                "title_authority": "odoo_action_result",
            },
        )
        self.assertNotIn("record_entry", entry_target)

    def test_existing_entry_target_receives_action_result_title_authority(self):
        action = navigation_entry_target.normalize_odoo_action_result(
            None,
            {
                "type": "ir.actions.act_window",
                "name": "Create reviewed item",
                "entry_target": {
                    "type": "compatibility",
                    "route": "/f/x.review/new",
                    "presentation": {"subtitle": "Review"},
                },
            },
        )

        self.assertEqual(
            action["entry_target"]["presentation"],
            {
                "subtitle": "Review",
                "title": "Create reviewed item",
                "title_authority": "odoo_action_result",
            },
        )

    def test_modal_form_action_preserves_explicit_view_without_guessing_menu_action(self):
        class _ActionModel:
            def sudo(self):
                return self

            def search(self, *_args, **_kwargs):
                raise AssertionError("explicit modal view must not guess a menu action")

        action = navigation_entry_target.normalize_odoo_action_result(
            {"ir.actions.act_window": _ActionModel()},
            {
                "type": "ir.actions.act_window",
                "res_model": "x.relation.wizard",
                "view_mode": "form",
                "view_id": 812,
                "target": "new",
            },
        )

        entry_target = action["entry_target"]
        self.assertEqual(entry_target["route"], "/f/x.relation.wizard/new")
        self.assertEqual(entry_target["compatibility_refs"]["view_id"], 812)
        self.assertNotIn("action_id", entry_target["compatibility_refs"])

    def test_explicit_record_destination_keeps_record_identity_without_guessing_action(self):
        class _ActionModel:
            def sudo(self):
                return self

            def search(self, *_args, **_kwargs):
                raise AssertionError("explicit record destination must not guess a menu action")

        action = navigation_entry_target.normalize_odoo_action_result(
            {"ir.actions.act_window": _ActionModel()},
            {
                "type": "ir.actions.act_window",
                "name": "关联单据",
                "res_model": "project.task",
                "res_id": 195,
                "view_mode": "form",
                "target": "current",
            },
            source_model="mail.notification",
            source_record_id=318,
        )

        entry_target = action["entry_target"]
        self.assertNotIn("action_id", action)
        self.assertNotIn("action_id", entry_target["compatibility_refs"])
        self.assertEqual(entry_target["compatibility_refs"]["model"], "project.task")
        self.assertEqual(
            {
                key: entry_target["record_entry"][key]
                for key in ("model", "record_id", "entry_intent")
            },
            {"model": "project.task", "record_id": 195, "entry_intent": "open"},
        )
        self.assertNotIn("action_id", entry_target["record_entry"])
        self.assertEqual(entry_target["presentation"]["title"], "关联单据")

    def test_undeclared_destination_still_resolves_the_model_action_identity(self):
        class _Action:
            id = 506

        class _ActionModel:
            def sudo(self):
                return self

            def search(self, *_args, **_kwargs):
                return _Action()

        action = navigation_entry_target.normalize_odoo_action_result(
            {"ir.actions.act_window": _ActionModel()},
            {
                "type": "ir.actions.act_window",
                "res_model": "sc.payment.execution",
                "view_mode": "tree,form",
                "target": "current",
            },
        )

        entry_target = action["entry_target"]
        self.assertEqual(entry_target["compatibility_refs"]["action_id"], 506)
        self.assertNotIn("record_entry", entry_target)

    def test_conflicting_explicit_action_does_not_become_the_record_entry_authority(self):
        class _ForeignAction:
            res_model = "mail.notification"

            def exists(self):
                return True

        class _ActionModel:
            def sudo(self):
                return self

            def browse(self, _action_id):
                return _ForeignAction()

            def search(self, *_args, **_kwargs):
                raise AssertionError("a declared destination must not resolve a replacement action")

        action = navigation_entry_target.normalize_odoo_action_result(
            {"ir.actions.act_window": _ActionModel()},
            {
                "type": "ir.actions.act_window",
                "id": 349,
                "name": "关联单据",
                "res_model": "project.task",
                "res_id": 195,
                "view_mode": "form",
                "target": "current",
            },
            source_model="mail.notification",
            source_record_id=318,
        )

        entry_target = action["entry_target"]
        self.assertNotIn("id", action)
        self.assertNotIn("action_id", action)
        self.assertNotIn("action_id", entry_target["compatibility_refs"])
        self.assertNotEqual(entry_target.get("route"), "/a/349")
        self.assertEqual(
            {
                key: entry_target["record_entry"][key]
                for key in ("model", "record_id", "entry_intent")
            },
            {"model": "project.task", "record_id": 195, "entry_intent": "open"},
        )

    def test_model_conflict_drops_all_action_and_scene_aliases_before_explicit_entry(self):
        foreign = types.SimpleNamespace(res_model="x.foreign", exists=lambda: True)
        actions = types.SimpleNamespace(browse=lambda _: foreign)
        actions.sudo = lambda: actions
        raw = {"type": "ir.actions.act_window", "target": "new", "res_model": "x.line",
               "id": 349, "action_id": 349, "actionId": 349, "xml_id": "x.foreign_action",
               "action_xmlid": "x.foreign_action", "scene_key": "entry.x.foreign_action",
               "sceneKey": "entry.x.foreign_action", "actionXmlid": "x.foreign_action"}
        for explicit in (False, True):
            with self.subTest(explicit=explicit):
                payload = dict(raw)
                if explicit:
                    payload["entry_target"] = {"type": "scene", "scene_key": raw["scene_key"],
                                               "compatibility_refs": {"action_id": 349}}
                action = navigation_entry_target.normalize_odoo_action_result(
                    {"ir.actions.act_window": actions}, payload, scene_key=raw["scene_key"],
                    source_model="x.foreign", menu_id=52)
                self.assertNotIn("foreign_action", str(action))
                self.assertNotIn("349", str(action))
                self.assertNotIn("scene_key", action["entry_target"])
                self.assertNotIn("menu_id", action["entry_target"]["compatibility_refs"])
                self.assertEqual(action["entry_target"]["route"], "/f/x.line/new")

    def test_foreign_action_identity_is_not_kept_for_an_undeclared_destination(self):
        class _ForeignAction:
            res_model = "mail.notification"

            def exists(self):
                return True

        class _OwnAction:
            id = 506

        class _ActionModel:
            def sudo(self):
                return self

            def browse(self, _action_id):
                return _ForeignAction()

            def search(self, *_args, **_kwargs):
                return _OwnAction()

        action = navigation_entry_target.normalize_odoo_action_result(
            {"ir.actions.act_window": _ActionModel()},
            {
                "type": "ir.actions.act_window",
                "id": 349,
                "res_model": "sc.payment.execution",
                "view_mode": "tree,form",
                "target": "current",
            },
        )

        self.assertEqual(action["action_id"], 506)
        self.assertEqual(action["id"], 506)

    def test_unreadable_action_identity_keeps_no_conflict_judgement_and_no_authority_claim(self):
        class _ActionModel:
            def sudo(self):
                return self

            def browse(self, _action_id):
                raise AssertionError("unreadable action: no conflict can be established")

            def search(self, *_args, **_kwargs):
                raise AssertionError("an explicit action identity must not be re-resolved")

        action = navigation_entry_target.normalize_odoo_action_result(
            {"ir.actions.act_window": _ActionModel()},
            {
                "type": "ir.actions.act_window",
                "id": 901,
                "res_model": "project.task",
                "res_id": 195,
                "view_mode": "form",
                "target": "current",
            },
            source_model="mail.notification",
            source_record_id=318,
        )

        entry_target = action["entry_target"]
        self.assertEqual(entry_target["compatibility_refs"]["action_id"], 901)
        # The identity is kept, but nothing in the entry claims the caller may
        # open it: authorization is adjudicated downstream, not here.
        for key in ("authorized", "permission", "access", "may_open"):
            self.assertNotIn(key, entry_target)
            self.assertNotIn(key, entry_target["compatibility_refs"])
            self.assertNotIn(key, entry_target["record_entry"])

    def test_matching_explicit_action_identity_is_preserved(self):
        class _Action:
            res_model = "project.task"

            def exists(self):
                return True

        class _ActionModel:
            def sudo(self):
                return self

            def browse(self, _action_id):
                return _Action()

            def search(self, *_args, **_kwargs):
                raise AssertionError("an explicit action identity must not be re-resolved")

        action = navigation_entry_target.normalize_odoo_action_result(
            {"ir.actions.act_window": _ActionModel()},
            {
                "type": "ir.actions.act_window",
                "id": 860,
                "res_model": "project.task",
                "res_id": 195,
                "view_mode": "form",
                "target": "current",
            },
            source_model="mail.notification",
            source_record_id=318,
        )

        entry_target = action["entry_target"]
        self.assertEqual(action["id"], 860)
        self.assertEqual(action["action_id"], 860)
        self.assertEqual(entry_target["compatibility_refs"]["action_id"], 860)
        self.assertEqual(entry_target["record_entry"]["action_id"], 860)

    def test_explicit_form_destination_is_not_replaced_by_matching_scene(self):
        original_loader = navigation_entry_target._load_scene_configs
        navigation_entry_target._load_scene_configs = lambda _env: [
            {
                "scene_key": "payments.list",
                "target": {
                    "menu_id": 627,
                    "action_id": 626,
                    "model": "sc.payment.execution",
                    "view_mode": "tree,form",
                },
            }
        ]
        try:
            action = navigation_entry_target.normalize_odoo_action_result(
                object(),
                {
                    "type": "ir.actions.act_window",
                    "id": 626,
                    "menu_id": 627,
                    "res_model": "sc.payment.execution",
                    "view_mode": "form",
                    "target": "new",
                },
            )
        finally:
            navigation_entry_target._load_scene_configs = original_loader

        entry_target = action["entry_target"]
        self.assertEqual(entry_target["type"], "compatibility")
        self.assertEqual(entry_target["route"], "/f/sc.payment.execution/new")
        self.assertEqual(entry_target["compatibility_refs"]["menu_id"], 627)
        self.assertEqual(entry_target["compatibility_refs"]["action_id"], 626)

        navigation_entry_target._load_scene_configs = lambda _env: [
            {"scene_key": "payments.list", "target": {"action_id": 626}}
        ]
        try:
            record_action = navigation_entry_target.normalize_odoo_action_result(
                object(),
                {
                    "type": "ir.actions.act_window",
                    "id": 626,
                    "menu_id": 627,
                    "res_model": "sc.payment.execution",
                    "res_id": 91,
                    "view_mode": "form",
                    "target": "current",
                },
            )
        finally:
            navigation_entry_target._load_scene_configs = original_loader

        record_target = record_action["entry_target"]
        self.assertEqual(record_target["type"], "compatibility")
        self.assertEqual(record_target["record_entry"]["model"], "sc.payment.execution")
        self.assertEqual(record_target["record_entry"]["record_id"], 91)


class TestNotificationExplicitEntryValidation(unittest.TestCase):
    def test_explicit_entry_does_not_skip_notification_validation(self):
        entry = {"type": "scene", "scene_key": "declared.scene", "route": "/s/declared.scene"}
        for params in (None, {"message": ""}, {"message": "notice", "type": ["info"]}, {"message": "notice", "next": {"type": "arbitrary"}}):
            with self.subTest(params=params), self.assertRaises(ValueError):
                navigation_entry_target.normalize_odoo_action_result(object(), {"type": "ir.actions.client", "tag": "display_notification", "params": params, "entry_target": entry})
        result = navigation_entry_target.normalize_odoo_action_result(object(), {"type": "ir.actions.client", "tag": "display_notification", "params": {"message": "Declared notice"}, "entry_target": entry})
        self.assertEqual(result["params"]["type"], "warning")
        self.assertFalse(result["params"]["sticky"])
        self.assertEqual(result["entry_target"]["route"], "/s/declared.scene")


if __name__ == "__main__":
    unittest.main()
