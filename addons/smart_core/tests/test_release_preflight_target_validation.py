from contextlib import nullcontext
# -*- coding: utf-8 -*-
import importlib.util
import sys
import types
import unittest
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock, patch


ROOT = Path(__file__).resolve().parents[3]


def _load_module(module_name: str, relative_path: str):
    target = ROOT / relative_path
    spec = importlib.util.spec_from_file_location(module_name, target)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    assert spec and spec.loader
    spec.loader.exec_module(module)
    return module


def _install_stubs():
    odoo = sys.modules.setdefault("odoo", types.ModuleType("odoo"))
    odoo.SUPERUSER_ID = 1
    odoo.api = SimpleNamespace(Environment=lambda cr, uid, ctx: None)
    odoo.fields = SimpleNamespace(Datetime=SimpleNamespace(now=lambda: "2026-01-01 00:00:00"))
    exceptions = sys.modules.setdefault("odoo.exceptions", types.ModuleType("odoo.exceptions"))
    for name in ("AccessError", "MissingError", "ValidationError"):
        if not hasattr(exceptions, name):
            setattr(exceptions, name, type(name, (Exception,), {}))
    sys.modules.setdefault("odoo.addons", types.ModuleType("odoo.addons"))
    modules_pkg = sys.modules.setdefault("odoo.modules", types.ModuleType("odoo.modules"))
    registry_mod = types.ModuleType("odoo.modules.registry")
    registry_mod.Registry = lambda db: None
    sys.modules["odoo.modules.registry"] = registry_mod
    modules_pkg.registry = registry_mod

    smart_core_pkg = sys.modules.setdefault("odoo.addons.smart_core", types.ModuleType("odoo.addons.smart_core"))
    smart_core_pkg.__path__ = [str(ROOT / "addons/smart_core")]
    core_pkg = sys.modules.setdefault("odoo.addons.smart_core.core", types.ModuleType("odoo.addons.smart_core.core"))
    core_pkg.__path__ = [str(ROOT / "addons/smart_core/core")]
    delivery_pkg = sys.modules.setdefault("odoo.addons.smart_core.delivery", types.ModuleType("odoo.addons.smart_core.delivery"))
    delivery_pkg.__path__ = [str(ROOT / "addons/smart_core/delivery")]

    _load_module(
        "odoo.addons.smart_core.core.source_authority",
        "addons/smart_core/core/source_authority.py",
    )

    delivery_engine_stub = types.ModuleType("odoo.addons.smart_core.delivery.delivery_engine")
    delivery_engine_stub.DeliveryEngine = type("DeliveryEngine", (), {"__init__": lambda self, env: None})
    sys.modules["odoo.addons.smart_core.delivery.delivery_engine"] = delivery_engine_stub

    promotion_stub = types.ModuleType("odoo.addons.smart_core.delivery.edition_release_snapshot_promotion_service")
    promotion_stub.EditionReleaseSnapshotPromotionService = type(
        "EditionReleaseSnapshotPromotionService",
        (),
        {"__init__": lambda self, env: None},
    )
    sys.modules["odoo.addons.smart_core.delivery.edition_release_snapshot_promotion_service"] = promotion_stub

    policy_stub = types.ModuleType("odoo.addons.smart_core.delivery.product_policy_service")
    policy_stub.ProductPolicyService = type("ProductPolicyService", (), {"__init__": lambda self, env: None})
    sys.modules["odoo.addons.smart_core.delivery.product_policy_service"] = policy_stub

    published_scene_stub = types.ModuleType("odoo.addons.smart_core.delivery.published_scene_surface_service")
    published_scene_stub.PublishedSceneSurfaceService = type(
        "PublishedSceneSurfaceService",
        (),
        {
            "__init__": lambda self, env: None,
            "build": lambda self, delivery, **kwargs: {
                "nav": deepcopy(delivery.get("nav") or []),
                "route_authority": deepcopy(delivery.get("route_authority") or {}),
                "navigation": {},
                "scene_shells": [],
            },
        },
    )
    sys.modules["odoo.addons.smart_core.delivery.published_scene_surface_service"] = published_scene_stub


_install_stubs()
TARGET = _load_module(
    "odoo.addons.smart_core.delivery.edition_release_snapshot_service",
    "addons/smart_core/delivery/edition_release_snapshot_service.py",
)
COMPOSITION = sys.modules[
    "odoo.addons.smart_core.delivery.product_scene_composition"
]


class TestReleasePreflightTargetValidation(unittest.TestCase):
    def test_tax_totals_must_project_a_structured_native_consumer(self):
        field = {
            "fieldCode": "totals", "nativeLocator": "/form[1]/field[1]",
            "componentConfig": {
                "nativeWidget": "account-tax-totals-field",
                "widgetProvenance": {"widgetSource": "native_explicit", "resolutionStatus": "ready"},
            },
            "fieldDescriptor": {
                "fieldType": "binary", "widgetType": "account-tax-totals-field",
                "semanticType": "readable_value",
            },
        }
        contract = {"pageInfo": {"viewType": "form"}, "layoutContract": {"containerTree": [field]}}
        self.assertFalse(TARGET.EditionReleaseSnapshotService._projected_widget_facts(contract))
        field["fieldDescriptor"]["semanticType"] = "tax_totals"
        self.assertEqual(list(TARGET.EditionReleaseSnapshotService._projected_widget_facts(contract).values()), [1])

    def test_native_tax_totals_require_authoritative_formatted_amounts(self):
        from odoo.addons.smart_core.core.native_tax_totals import valid_native_tax_totals

        row = {"tax_group_id": 3, "tax_group_name": "VAT", "tax_group_amount": 26,
               "formatted_tax_group_amount": "¥26", "formatted_tax_group_base_amount": "¥200"}
        totals = {"formatted_amount_untaxed": "¥200", "formatted_amount_total": "¥226",
                  "subtotals": [{"name": "Untaxed", "formatted_amount": "¥200"}],
                  "groups_by_subtotal": {"Untaxed": [row]}}
        self.assertTrue(valid_native_tax_totals(False))
        self.assertTrue(valid_native_tax_totals(None))
        self.assertTrue(valid_native_tax_totals(totals))
        self.assertTrue(valid_native_tax_totals({**totals, "subtotals": [], "groups_by_subtotal": {}}))
        for invalid in ["226", {"formatted_amount_total": "¥226"},
                        {**totals, "groups_by_subtotal": {}},
                        {**totals, "groups_by_subtotal": {"Untaxed": [row], "Hidden": [{**row, "tax_group_id": 7}]}},
                        {**totals, "groups_by_subtotal": {"Untaxed": [row, row]}},
                        {**totals, "subtotals": totals["subtotals"] * 2},
                        {**totals, "subtotals": [*totals["subtotals"], {"name": "Second", "formatted_amount": "¥200"}],
                         "groups_by_subtotal": {"Untaxed": [row], "Second": [row]}},
                        {**totals, "amount_total": "226"},
                        {**totals, "amount_untaxed": float("inf")},
                        {**totals, "groups_by_subtotal": {"Untaxed": [{**row, "tax_group_amount": "26"}]}}]:
            self.assertFalse(valid_native_tax_totals(invalid))

    def test_native_tax_totals_reject_invalid_payload_before_orm_mutation(self):
        from odoo.addons.smart_core.core.native_operation_proxy import NativeOperationProxy
        from odoo.addons.smart_core.core.native_tax_totals import EmptyInvoiceTaxTotalsError
        from odoo.exceptions import ValidationError

        fields = {
            "totals": SimpleNamespace(type="binary", inverse="_inverse_tax_totals"),
            "attachment": SimpleNamespace(type="binary", inverse=None),
        }
        model = Mock(_fields=fields)
        model.get_invoice_types.return_value = ["out_invoice", "in_invoice", "out_receipt"]
        model.default_get.return_value = {"move_type": "out_receipt"}
        invoice = Mock()
        invoice.is_invoice.return_value = True
        entry = Mock()
        entry.is_invoice.return_value = False
        records = MagicMock(_fields=fields)
        records.get_invoice_types.return_value = model.get_invoice_types.return_value
        records.__iter__.return_value = [entry, invoice]
        proxy = NativeOperationProxy({})
        no_tax = {"subtotals": [], "groups_by_subtotal": {},
                  "formatted_amount_untaxed": "¥200", "formatted_amount_total": "¥200"}
        hidden_tax = {**no_tax, "groups_by_subtotal": {"Hidden": []}}

        for value, error in ((None, EmptyInvoiceTaxTotalsError), (False, EmptyInvoiceTaxTotalsError),
                             (hidden_tax, ValidationError)):
            for operation, target, values in (
                (proxy.create, model, {"move_type": "out_invoice", "totals": value}),
                (proxy.create, model, {"totals": value}),
                (proxy.write, records, {"totals": value}),
                (proxy.write, records, {"move_type": "in_invoice", "totals": value}),
            ):
                with self.subTest(operation=operation.__name__, values=values):
                    with self.assertRaises(error):
                        operation(target, values)
        model.create.assert_not_called()
        records.write.assert_not_called()

        for value in (None, False):
            records.__iter__.return_value = [entry]
            proxy.write(records, {"totals": value, "attachment": value})
            records.write.assert_called_with({"totals": value, "attachment": value})
            proxy.create(model, {"move_type": "entry", "totals": value})
            model.create.assert_called_with({"move_type": "entry", "totals": value})
            proxy.write(records, {"move_type": "entry", "totals": value})
            records.write.assert_called_with({"move_type": "entry", "totals": value})

        records.__iter__.return_value = [invoice]
        proxy.write(records, {"totals": no_tax})
        records.write.assert_called_with({"totals": no_tax})
        proxy.create(model, {"move_type": "out_invoice", "totals": no_tax})
        model.create.assert_called_with({"move_type": "out_invoice", "totals": no_tax})
        model.default_get.reset_mock()
        proxy.create(model, {"attachment": False})
        model.create.assert_called_with({"attachment": False})
        model.default_get.assert_not_called()
        proxy.write(records, {"attachment": None})
        records.write.assert_called_with({"attachment": None})

    def test_native_tax_totals_in_embedded_tree_and_form_block_empty_database(self):
        widget = "account-tax-totals-field"
        source_env = {"test.native": SimpleNamespace(get_view=lambda **options: {
            "arch": f'<form><field name="lines"><tree><field name="totals" widget="{widget}"/></tree>'
                    f'<form><field name="totals" widget="{widget}"/></form></field></form>',
        })}
        action = SimpleNamespace(id=5, res_model="test.native", views=[(12, "form")])
        service = TARGET.EditionReleaseSnapshotService(env={})
        contract = {"pageInfo": {"viewType": "form"}, "layoutContract": {"containerTree": [{
            "fieldCode": "lines", "fieldDescriptor": {"fieldType": "one2many", "subview": {
                "tree": {"columns": [], "column_occurrences": [{
                    "name": "totals", "widget": widget, "widget_source": "native_explicit",
                    "native_locator": "/form[1]/field[1]/tree[1]/field[1]",
                }]},
                "form": {"layout": [{
                    "type": "field", "name": "totals", "fieldInfo": {"widget": widget, "widget_source": "native_explicit"},
                    "native_locator": "/form[1]/field[1]/form[1]/field[1]",
                }]},
            }},
        }]}}
        with patch.object(service, "_project_release_action_view", return_value=contract), patch.object(
            service, "_native_tax_totals_records_ready", return_value=True
        ) as sample_records:
            issues = service._native_action_widget_issues(source_env, action, {"page_key": "test.native"})
        self.assertEqual(len(issues), 2)
        self.assertTrue(all(issue["code"] == "SOURCE_ACTION_WIDGET_NOT_DELIVERED" for issue in issues))
        sample_records.assert_not_called()
    def test_immediate_release_preflights_distinct_draft_and_frozen_targets_once(self):
        service = TARGET.EditionReleaseSnapshotService(env={})
        frozen = {"page_key": "menu.a", "enabled": True, "release_state": "released", "action_id": 12}
        changed = {**frozen, "action_id": 15}
        draft_only = {"page_key": "menu.b", "menu_id": 20}
        snapshot = SimpleNamespace(
            meta_json={"release_draft": {"pages": [frozen]}},
            snapshot_json={"policy": {"menu_groups": []}},
        )
        with patch.object(service, "_target_integrity_check", return_value={"blocking": False}), patch.object(
            service, "_source_target_check", return_value={"blocking": False},
        ) as check:
            service.assert_release_native_widget_support(
                snapshot, additional_targets=[deepcopy(frozen), changed, draft_only],
            )
        check.assert_called_once_with([frozen, changed, draft_only], validate_widgets=True)

    def test_deferred_check_still_blocks_a_draft_only_native_target(self):
        service = TARGET.EditionReleaseSnapshotService(env={})
        frozen = {"page_key": "menu.a", "enabled": True, "release_state": "released", "action_id": 12}
        snapshot = SimpleNamespace(
            meta_json={"release_draft": {"pages": [frozen]}},
            snapshot_json={"policy": {"menu_groups": []}},
        )
        with patch.object(service, "_target_integrity_check", return_value={"blocking": False}), patch.object(
            service, "_source_target_check",
            return_value={"blocking": True, "issues": [{"message": "native widget unsupported"}]},
        ):
            with self.assertRaisesRegex(ValueError, "RELEASE_PREFLIGHT_BLOCKED:.*native widget unsupported"):
                service.assert_release_native_widget_support(
                    snapshot, additional_targets=[{"page_key": "draft-only", "action_id": 25}],
                )

    def test_purchase_widget_regressions_and_effective_search_diagnostics(self):
        action = SimpleNamespace(
            id=695, res_model="purchase.order", views=[(12, "form")],
            search_view_id=SimpleNamespace(id=13),
        )
        page = {"menu_xmlid": "fixture.purchase", "action_xmlid": "fixture.action_purchase"}
        service = TARGET.EditionReleaseSnapshotService(env={})
        form = '<form><button name="preview"/><field name="on_time_rate"/></form>'
        search = '<search><field name="name"/></search>'
        declarations = {"form": form, "search": search}
        model = SimpleNamespace(get_view=lambda **opts: {
            "id": opts["view_id"], "arch": declarations[opts["view_type"]],
        })
        source = {"purchase.order": model}
        self.assertEqual(service._native_action_widget_issues(source, action, page), [])
        for view, arch, widget, location in (
            ("form", '<form><widget name="toaster_button"/></form>', "toaster_button", "form(12)"),
            ("form", '<form><field name="on_time_rate" widget="integer"/></form>', "integer", "on_time_rate"),
            ("search", '<search><field name="name" widget="unregistered_search"/></search>', "unregistered_search", "search(13)"),
        ):
            with self.subTest(widget=widget), patch.dict(declarations, {view: arch}):
                issues = service._native_action_widget_issues(source, action, page)
                self.assertEqual([issue["code"] for issue in issues], ["SOURCE_ACTION_WIDGET_UNSUPPORTED"])
                self.assertIn(location, issues[0]["message"])
                self.assertIn(widget, issues[0]["message"])
                self.assertEqual(issues[0]["action_xmlid"], page["action_xmlid"])

    def test_native_widget_preflight_checks_nondefault_views(self):
        source_env = {"test.native": SimpleNamespace(get_view=lambda **options: {
            "arch": {
                "tree": '<tree><field name="state" widget="activity_exception"/></tree>',
                "form": '<form><field name="owner" widget="many2one_avatar_employee"/>'
                        '<field name="deadline" widget="future_editor"/></form>',
            }[options["view_type"]],
        })}
        action = SimpleNamespace(id=5, res_model="test.native", views=[(11, "tree"), (12, "form")])
        service = TARGET.EditionReleaseSnapshotService(env={})
        tree_contract = {"pageInfo": {"viewType": "form"}, "layoutContract": {"containerTree": [{"widgetList": [{
            "fieldCode": "state",
            "componentConfig": {"nativeWidget": "activity_exception", "widgetProvenance": {
                "widgetSource": "native_explicit", "resolutionStatus": "fallback",
            }},
            "fieldDescriptor": {"widgetType": "activity_exception"},
        }]}]}}
        avatar = {"fieldCode": "owner", "nativeLocator": "/form[1]/field[1]", "componentConfig": {
            "nativeWidget": "many2one_avatar_employee", "widgetProvenance": {
                "widgetSource": "native_explicit", "resolutionStatus": "ready",
            },
        }, "fieldDescriptor": {"widgetType": "many2one_avatar_employee"}}
        tree_contract["layoutContract"]["containerTree"][0]["widgetList"].append(avatar)
        with patch.object(service, "_project_release_action_view", return_value=tree_contract):
            issues = service._native_action_widget_issues(source_env, action, {"page_key": "test.native"})
        self.assertEqual(len(issues), 1)
        self.assertIn("future_editor", str(issues[0]))
        self.assertIn("form(12)", str(issues[0]))

    def test_form_preflight_uses_the_recordless_create_contract(self):
        handler = Mock()
        handler.return_value.handle.return_value = SimpleNamespace(ok=True, data={"pageInfo": {}})
        mocked_module = SimpleNamespace(UiContractV2Handler=handler)
        action = SimpleNamespace(id=5, get_external_id=lambda: {5: "test.native_action"})
        with patch.dict(sys.modules, {"odoo.addons.smart_core.handlers.ui_contract_v2": mocked_module}):
            TARGET.EditionReleaseSnapshotService._project_release_action_view({}, action, "form")
        params = handler.call_args.kwargs["payload"]["params"]
        self.assertEqual(params["render_profile"], "create")
        self.assertNotIn("record_id", params)

    def test_record_bound_badge_requires_a_matching_record_projection(self):
        model = Mock()
        model.get_view.return_value = {
            "arch": '<form><button type="object" name="action_open_lines">'
                    '<field name="line_count" widget="statinfo"/></button></form>',
        }
        model.with_context.return_value.search.return_value = [SimpleNamespace(id=17)]
        class Environment(dict):
            uid = 8
            context = {"lang": "zh_CN"}
        source_env = Environment({"test.native": model})
        action = SimpleNamespace(
            id=5, res_model="test.native", views=[(11, "form")],
            domain="[('active', '=', True)]", context="{'active_test': False}",
        )
        page = {"page_key": "test.native"}
        service = TARGET.EditionReleaseSnapshotService(env={})
        empty = {"pageInfo": {"viewType": "form"}}
        badge = {"pageInfo": {"viewType": "form"}, "layoutContract": {"containerTree": [{
            "type": "button", "action": {"badge": {"count_field": "line_count"}},
        }]}}
        from ast import literal_eval
        with patch.dict(sys.modules, {
            "odoo.tools.safe_eval": SimpleNamespace(safe_eval=lambda text, _scope: literal_eval(text)),
        }):
            with patch.object(service, "_project_release_action_view", side_effect=[empty, badge]) as project:
                self.assertEqual(service._native_action_widget_issues(source_env, action, page), [])
                self.assertEqual(project.call_args.kwargs, {"render_profile": "readonly"})
                model.with_context.assert_not_called()
            with patch.object(service, "_project_release_action_view", side_effect=[empty, {}, badge]) as project:
                self.assertEqual(service._native_action_widget_issues(source_env, action, page), [])
                self.assertEqual(project.call_args.kwargs, {"render_profile": "readonly", "widget_layout_only": True})
                model.with_context.assert_not_called()
            with patch.object(service, "_project_release_action_view", side_effect=[empty, empty, badge]) as project:
                self.assertEqual(service._native_action_widget_issues(source_env, action, page), [])
                self.assertEqual(project.call_args.kwargs, {"record_id": 17})
                model.with_context.assert_called_once_with({"lang": "zh_CN", "active_test": False})
                model.with_context.return_value.search.assert_called_once_with([("active", "=", True)], limit=3)
            with patch.object(service, "_project_release_action_view", side_effect=[empty, empty, empty]):
                issues = service._native_action_widget_issues(source_env, action, page)
                self.assertEqual([issue["code"] for issue in issues], ["SOURCE_ACTION_WIDGET_NOT_DELIVERED"])

    def test_registered_widget_missing_from_the_delivered_contract_blocks_release(self):
        source_env = {"test.native": SimpleNamespace(get_view=lambda **options: {
            "arch": '<kanban><templates><field name="activity_ids" widget="kanban_activity"/></templates></kanban>',
        })}
        action = SimpleNamespace(id=5, res_model="test.native", views=[(11, "kanban")])
        service = TARGET.EditionReleaseSnapshotService(env={})
        contract = {"layoutContract": {"containerTree": [{"widgetList": [{
            "fieldCode": "activity_ids",
            "attributes": {"widget": "kanban_activity"},
            "componentConfig": {},
            "fieldDescriptor": {"widgetType": "one2many"},
        }]}]}}
        with patch.object(service, "_project_release_action_view", return_value=contract):
            issues = service._native_action_widget_issues(source_env, action, {"page_key": "test.native"})
        self.assertEqual([issue["code"] for issue in issues], ["SOURCE_ACTION_WIDGET_NOT_DELIVERED"])

    def test_section_widget_requires_a_consumable_row_discriminator(self):
        field = {
            "fieldType": "one2many", "subview": {"tree": {
                "columns_schema": [{"name": "name", "type": "text"}],
                "column_occurrences": [{
                    "name": "name", "widget": "section_and_note_text",
                    "widget_source": "native_explicit",
                    "native_locator": "/form[1]/field[1]/tree[1]/field[1]",
                }],
            }},
        }
        contract = {"pageInfo": {"viewType": "form"}, "layoutContract": {"containerTree": [{
            "fieldCode": "lines", "fieldDescriptor": field,
        }]}}
        service = TARGET.EditionReleaseSnapshotService(env={})
        self.assertFalse(service._projected_widget_facts(contract))
        field["subview"]["tree"]["columns_schema"].append({"name": "display_type", "type": "selection"})
        self.assertEqual(service._projected_widget_facts(contract), {
            (("lines", "tree"), "/form[1]/field[1]/tree[1]/field[1]",
             "field", "name", "section_and_note_text"): 1,
        })

    def test_navigation_widget_requires_a_row_action_at_its_field_location(self):
        location = "/tree[1]/field[1]"
        expected = {((), location, "field", "entry_label", "open_move_widget"): 1}
        rule = {
            "sourceChannel": "native_tree_row_action", "sourceWidgetId": "page.row",
            "button": {"name": "action_open_business_doc"},
            "nativeIdentity": {"nativeLocator": location, "authoritative": True},
        }
        contract = {"actionContract": {"actionRuleList": [rule]}}
        service = TARGET.EditionReleaseSnapshotService(env={})
        self.assertEqual(service._widget_navigation_facts(contract, expected), expected)
        rule["nativeIdentity"]["nativeLocator"] = "/tree[1]/button[1]"
        self.assertFalse(service._widget_navigation_facts(contract, expected))

    def test_activity_widget_requires_the_rendered_occurrence_and_currency_metadata(self):
        amount = {
            "name": "amount", "widget": "monetary", "native_locator": "amount-cell",
            "field_type": "monetary", "currency_field": "currency_id",
        }
        status = {"name": "state", "widget": "badge", "native_locator": "state-cell"}
        profile = {
            "sourceAuthority": {"kind": "native_activity_view_projection"}, "actionCount": 0,
            "fieldOccurrences": [amount, status],
            "template": {"nodes": [
                {"tag": "field", "native_locator": "amount-cell",
                 "attributes": {"name": "amount", "widget": "monetary"}},
                {"tag": "field", "native_locator": "state-cell",
                 "attributes": {"name": "state", "widget": "badge", "invisible": "1"}},
            ]},
        }
        service = TARGET.EditionReleaseSnapshotService(env={})
        self.assertEqual(service._activity_widget_facts(profile), {
            ((), "", "field", "amount", "monetary"): 1,
        })
        del amount["currency_field"]
        self.assertFalse(service._activity_widget_facts(profile))

    def test_subview_widget_cannot_be_satisfied_by_the_same_root_widget(self):
        xml = TARGET.ElementTree.fromstring(
            '<form><field name="assignee" widget="many2one_avatar_employee"/>'
            '<field name="line_ids"><tree><field name="assignee" widget="many2one_avatar_employee"/>'
            '<field name="assignee" widget="many2one_avatar_employee"/></tree></field></form>'
        )
        root = {
            "fieldCode": "assignee", "nativeLocator": "/form[1]/field[1]",
            "componentConfig": {"nativeWidget": "many2one_avatar_employee", "widgetProvenance": {
                "widgetSource": "native_explicit", "resolutionStatus": "ready",
            }},
            "fieldDescriptor": {"widgetType": "many2one_avatar_employee"},
        }
        child = {
            "fieldCode": "line_ids", "fieldDescriptor": {"subview": {"tree": {"column_occurrences": [{
                "name": "assignee", "widget": "many2one_avatar_employee", "widget_source": "native_explicit",
                "native_locator": "/form[1]/field[2]/tree[1]/field[1]",
            }, {
                "name": "assignee", "widget": "many2one_avatar_employee", "widget_source": "native_explicit",
                "native_locator": "/form[1]/field[3]/tree[1]/field[2]",
            }]}}},
        }
        service = TARGET.EditionReleaseSnapshotService
        contract = {"pageInfo": {"viewType": "form"}, "layoutContract": {
            "containerTree": [{"widgetList": [root, child]}],
        }}
        missing = service._effective_widget_facts(xml) - service._projected_widget_facts(contract)
        self.assertEqual(dict(missing), {
            (("line_ids", "tree"), "/form[1]/field[2]/tree[1]/field[2]",
             "field", "assignee", "many2one_avatar_employee"): 1,
        })

    def test_many2many_picker_does_not_deliver_its_inline_subview_widgets(self):
        service = TARGET.EditionReleaseSnapshotService
        field = {"fieldType": "many2many", "subview": {"tree": {"column_occurrences": [{
            "name": "color", "widget": "color_picker", "widget_source": "native_explicit",
            "native_locator": "/form[1]/field[1]/tree[1]/field[1]",
        }]}}}
        contract = {"pageInfo": {"viewType": "form"}, "layoutContract": {
            "containerTree": [{"widgetList": [{"fieldCode": "tags", "fieldDescriptor": field}]}],
        }}
        self.assertFalse(service._projected_widget_facts(contract))
        field["subview"]["readonlyColorTree"] = {
            "colorLocator": "/form[1]/field[1]/tree[1]/field[1]", "colorField": "color",
        }
        self.assertFalse(service._projected_widget_facts(contract))
        field["relationEntry"] = {"can_read": True}
        self.assertEqual(sum(service._projected_widget_facts(contract).values()), 1)
        field["fieldType"] = "one2many"
        self.assertEqual(sum(service._projected_widget_facts(contract).values()), 1)

    def test_kanban_activity_descriptor_without_collaboration_blocks_release(self):
        source_env = {"test.native": SimpleNamespace(get_view=lambda **options: {
            "arch": '<kanban><templates><field name="activity_ids" widget="kanban_activity"/></templates></kanban>',
        })}
        action = SimpleNamespace(id=5, res_model="test.native", views=[(11, "kanban")])
        service = TARGET.EditionReleaseSnapshotService(env={})
        contract = {"layoutContract": {"containerTree": [{"widgetList": [{
            "fieldCode": "activity_ids",
            "componentConfig": {"nativeWidget": "kanban_activity", "widgetProvenance": {
                "widgetSource": "native_explicit", "resolutionStatus": "fallback",
            }},
            "fieldDescriptor": {"widgetType": "kanban_activity"},
        }]}]}}
        with patch.object(service, "_project_release_action_view", return_value=contract):
            issues = service._native_action_widget_issues(source_env, action, {"page_key": "test.native"})
        self.assertEqual([issue["code"] for issue in issues], ["SOURCE_ACTION_WIDGET_RUNTIME_MISSING"])

    def test_legacy_snapshot_without_checkable_declared_scope_fails_closed(self):
        service = TARGET.EditionReleaseSnapshotService(env={})
        with self.assertRaisesRegex(ValueError, "RELEASE_WIDGET_SCOPE_UNAVAILABLE"):
            service.assert_release_native_widget_support(SimpleNamespace(meta_json={}, snapshot_json={}))

    def test_rollback_rejects_policy_without_recoverable_targets_before_writing(self):
        current = SimpleNamespace(write=Mock())
        target = SimpleNamespace(
            active=True, state="superseded", product_key="test.native",
            exists=lambda: True, write=Mock(), id=8, meta_json={}, released_at=None,
            snapshot_json={"policy": {"product_key": "test.native"}}, to_runtime_dict=lambda: {},
        )
        model = SimpleNamespace(search=lambda *args, **kwargs: current, browse=lambda rid: target)
        service = TARGET.EditionReleaseSnapshotService(env={})
        with patch.object(service, "_model", return_value=model):
            with self.assertRaisesRegex(ValueError, "RELEASE_WIDGET_SCOPE_UNAVAILABLE"):
                service.rollback_to_snapshot(product_key="test.native", target_snapshot_id=8)
        current.write.assert_not_called()
        target.write.assert_not_called()

    def test_rollback_keeps_active_snapshot_when_target_widget_check_fails(self):
        current = SimpleNamespace(write=Mock())
        target = SimpleNamespace(
            active=True, state="superseded", product_key="test.native",
            exists=lambda: True, write=Mock(),
        )
        model = SimpleNamespace(search=lambda *args, **kwargs: current, browse=lambda rid: target)
        service = TARGET.EditionReleaseSnapshotService(env={})
        with patch.object(service, "_model", return_value=model), patch.object(
            service, "assert_release_native_widget_support", side_effect=ValueError("RELEASE_PREFLIGHT_BLOCKED"),
        ):
            with self.assertRaisesRegex(ValueError, "RELEASE_PREFLIGHT_BLOCKED"):
                service.rollback_to_snapshot(product_key="test.native", target_snapshot_id=8)
        current.write.assert_not_called()
        target.write.assert_not_called()

    def test_recoverable_scene_page_needs_no_native_action(self):
        service = TARGET.EditionReleaseSnapshotService(env={})
        page = {"page_key": "test.scene", "scene_key": "test.scene", "route": "/s/test.scene",
                "enabled": True, "release_state": "released"}
        service.assert_release_native_widget_support(SimpleNamespace(
            meta_json={"release_draft": {"pages": [page]}}, snapshot_json={},
        ))

    def test_autosave_widget_requires_editable_consumable_business_column(self):
        service = TARGET.EditionReleaseSnapshotService(env={})
        row = {"name": "tags", "field_type": "many2many", "widget": "autosave_many2many_tags",
               "widget_source": "native_explicit", "native_locator": "/tree[1]/field[1]",
               "fieldDescriptor": {"relationEntry": {"can_read": True}}}
        tree = {"capabilities": {"inline_edit": True, "can_write": True},
                "columns": [{"name": "tags"}], "column_occurrences": [row]}
        subview = {"tree": tree, "policies": {"inline_edit": True}}
        contract = {"layoutContract": {"containerTree": [{
            "fieldCode": "lines", "fieldDescriptor": {"fieldType": "one2many", "subview": subview},
        }]}}
        self.assertTrue(service._projected_widget_facts(contract))
        tree["columns"] = []
        self.assertFalse(service._projected_widget_facts(contract))
        tree["columns"] = [{"name": "tags"}]
        row["fieldDescriptor"]["relationEntry"]["can_read"] = False
        self.assertFalse(service._projected_widget_facts(contract))

    def test_native_widget_preflight_resolves_xmlid_only_page(self):
        action = SimpleNamespace(
            _name="ir.actions.act_window", id=9, type="ir.actions.act_window",
            res_model="test.native", exists=lambda: True,
        )
        menu = SimpleNamespace(_name="ir.ui.menu", id=7, action=action, exists=lambda: True)
        records = {
            "test.native_menu": menu,
            "test.native_action": action,
        }

        class Source(dict):
            def ref(self, xmlid, raise_if_not_found=True):
                return records.get(xmlid, False)

        source = Source()
        source.context = {}
        source.cr = SimpleNamespace(dbname="source")
        source.registry = SimpleNamespace(models={"test.native"})
        model = SimpleNamespace(sudo=lambda: model, browse=lambda rid: action)
        source["ir.actions.actions"] = model
        source["ir.actions.act_window"] = model
        service = TARGET.EditionReleaseSnapshotService(source)
        pages = [{"page_key": "native", "menu_xmlid": "test.native_menu", "action_xmlid": "test.native_action", "res_model": "test.native"}]
        self.assertFalse(service._target_integrity_check(pages)["blocking"])
        targets = service._widget_release_targets([], {"business_scene_composition": {
            "scenarios": [{"active": True, "bindings": [{"menu_key": "test.native_menu"}]}],
        }})
        self.assertEqual([row["menu_xmlid"] for row in targets], ["test.native_menu"])
        with patch.object(
            service, "_native_action_widget_issues", return_value=[{"code": "SOURCE_ACTION_WIDGET_UNSUPPORTED"}],
        ) as widgets:
            check = service._source_target_check(pages, validate_widgets=True)
            self.assertTrue(check["blocking"])
            widgets.assert_called_once_with(source, action, {**pages[0], "action_id": action.id})

    def test_release_rechecks_widgets_for_frozen_effective_pages(self):
        page = {"page_key": "test.native", "enabled": True, "release_state": "released",
                "route": "/s/test.native", "scene_key": "test.native"}
        retired = {"page_key": "retired.native", "enabled": True, "release_state": "retired"}
        snapshot = SimpleNamespace(meta_json={"release_draft": {"pages": [page, retired]}})
        service = TARGET.EditionReleaseSnapshotService(env={})
        with patch.object(service, "_source_target_check", return_value={
            "blocking": True,
            "issues": [{"message": "test.native / form(12) / deadline: future_editor"}],
        }) as check:
            with self.assertRaisesRegex(ValueError, "RELEASE_PREFLIGHT_BLOCKED:.*future_editor"):
                service.assert_release_native_widget_support(snapshot)
            check.assert_called_once_with([page], validate_widgets=True)

    def test_legacy_snapshot_fingerprint_without_scene_composition_is_preserved(self):
        policy = {
            "product_key": "construction.standard",
            "state": "stable",
            "access_level": "public",
            "allowed_role_codes": ["owner"],
        }
        pages = [{
            "page_key": "smart_construction_core.menu_sc_home",
            "release_state": "released",
            "enabled": True,
            "access_level": "public",
            "route": "/s/workspace.home",
            "menu_id": 10,
            "action_id": 0,
            "menu_xmlid": "smart_construction_core.menu_sc_home",
            "res_model": "",
            "scene_key": "workspace.home",
        }]

        legacy = TARGET.EditionReleaseSnapshotService._draft_fingerprint(
            policy=policy,
            pages=pages,
        )
        current = TARGET.EditionReleaseSnapshotService._draft_fingerprint(
            policy={**policy, "business_scene_composition": {}},
            pages=pages,
        )

        self.assertEqual(
            legacy,
            "ed6c294c3066cd4214415bac35213c287e642898b916674cf283b4c5986b74af",
        )
        self.assertNotEqual(legacy, current)
        self.assertNotEqual(
            legacy,
            TARGET.EditionReleaseSnapshotService._draft_fingerprint(
                policy=policy,
                pages=[{**pages[0], "route": "/s/changed"}],
            ),
        )

    def test_business_scene_composition_changes_draft_identity(self):
        service = TARGET.EditionReleaseSnapshotService(env={})
        policy = {
            "product_key": "construction.standard",
            "state": "stable",
            "access_level": "public",
            "allowed_role_codes": [],
            "menu_groups": [],
            "scenes": [],
            "capabilities": [],
        }
        first = {
            "schema": "construction.scenario_product_surface.v2",
            "scenarios": [{"key": "project", "name": "Project", "sequence": 10}],
        }
        second = deepcopy(first)
        second["scenarios"][0]["name"] = "Project renamed"

        with patch.object(COMPOSITION, "normalize_product_policy_for_env", side_effect=lambda env, row: deepcopy(row)):
            with patch.object(COMPOSITION, "call_extension_hook_first", return_value=first):
                first_policy = service._compose_policy_draft(policy)
            with patch.object(COMPOSITION, "call_extension_hook_first", return_value=second):
                second_policy = service._compose_policy_draft(policy)

        self.assertEqual(
            first_policy["business_scene_composition"],
            first,
        )
        self.assertNotEqual(
            TARGET.EditionReleaseSnapshotService._draft_fingerprint(
                policy=first_policy,
                pages=[],
            ),
            TARGET.EditionReleaseSnapshotService._draft_fingerprint(
                policy=second_policy,
                pages=[],
            ),
        )

    def test_freeze_surface_carries_published_scene_composition(self):
        composition = {
            "schema": "construction.scenario_product_surface.v2",
            "centers": [{
                "key": "construction.center.project",
                "name": "Project",
                "sequence": 20,
                "scenarios": ["project"],
            }],
            "source_db": "product_db",
            "scenarios": [{
                "key": "project",
                "name": "Project",
                "active": True,
                "sequence": 0,
                "bindings": [{
                    "menu_key": "menu:7",
                    "menu_id": 7,
                    "center_key": "construction.center.project",
                    "intent": "view",
                    "sequence": 0,
                }],
            }],
        }
        policy = {
            "product_key": "construction.standard",
            "base_product_key": "construction",
            "edition_key": "standard",
            "state": "stable",
            "access_level": "public",
            "allowed_role_codes": [],
            "label": "Construction",
            "version": "v1",
            "menu_groups": [],
            "scenes": [],
            "capabilities": [],
        }
        action = SimpleNamespace(res_model="project.project")
        menu = SimpleNamespace(
            id=7,
            _name="ir.ui.menu",
            action=action,
            get_external_id=lambda: {},
        )
        menu_model = SimpleNamespace(
            sudo=lambda: menu_model,
            browse=lambda menu_id: SimpleNamespace(
                exists=lambda: menu if menu_id == 7 else [],
            ),
        )
        class Env:
            cr = SimpleNamespace(dbname="product_db", savepoint=nullcontext)

            def __getitem__(self, model_name):
                if model_name == "ir.ui.menu":
                    return menu_model
                raise KeyError(model_name)

            def ref(self, *args, **kwargs):
                return None

        env = Env()
        service = TARGET.EditionReleaseSnapshotService(env=env)
        service.policy_service.resolve_policy_identity = lambda **kwargs: (
            "construction.standard",
            "construction",
            "standard",
        )
        service.policy_service.get_policy = lambda **kwargs: deepcopy(policy)
        service.policy_service.center_index = lambda payload: {
            "centers": [],
            "by_menu": {},
        }
        service._default_requested_role_context = lambda **kwargs: {
            "role_code": "owner",
            "source": "explicit",
        }
        service._model_registered = lambda model_name: model_name in {
            "ir.ui.menu",
            "project.project",
        }
        service.delivery_engine = SimpleNamespace(
            build=lambda **kwargs: {
                "product_key": "construction.standard",
                "base_product_key": "construction",
                "edition_key": "standard",
                "nav": [],
                "route_authority": {
                    "primary_actions": [],
                    "role_home_actions": [],
                    "contextual_actions": [],
                    "admin_actions": [],
                    "denied_actions": [],
                    "menu_containers": [],
                },
                "capabilities": [],
                "scenes": [],
                "meta": {},
            }
        )

        with patch.object(COMPOSITION, "normalize_product_policy_for_env", side_effect=lambda env, row: deepcopy(row)), patch.object(
            COMPOSITION,
            "call_extension_hook_first",
            return_value=composition,
        ):
            payload = service.build_freeze_surface(
                product_key="construction.standard",
            )

        self.assertEqual(
            payload["policy"]["business_scene_composition"],
            composition,
        )
        self.assertEqual(payload["business_scene_composition"], composition)

    def test_freeze_accepts_valid_scene_composition_without_legacy_pages(self):
        composition = {
            "schema": "construction.scenario_product_surface.v2",
            "centers": [{
                "key": "construction.center.project",
                "name": "Project",
                "sequence": 20,
                "scenarios": ["project"],
            }],
            "source_db": "product_db",
            "scenarios": [{
                "key": "project",
                "name": "Project",
                "active": True,
                "sequence": 0,
                "bindings": [{
                    "menu_key": "menu:7",
                    "menu_id": 7,
                    "center_key": "construction.center.project",
                    "intent": "view",
                    "sequence": 0,
                }],
            }],
        }
        policy = {
            "product_key": "construction.standard",
            "base_product_key": "construction",
            "edition_key": "standard",
            "state": "stable",
            "access_level": "public",
            "allowed_role_codes": [],
            "label": "Construction",
            "version": "v1",
            "menu_groups": [],
            "scenes": [],
            "capabilities": [],
        }

        class SnapshotRecord:
            id = 91

            def __init__(self, values):
                self.values = values

            def to_runtime_dict(self):
                return {
                    "id": self.id,
                    "product_key": self.values["product_key"],
                    "version": self.values["version"],
                    "snapshot_json": self.values["snapshot_json"],
                    "meta_json": self.values["meta_json"],
                }

        class SnapshotModel:
            def __init__(self):
                self.created = []

            def search(self, *args, **kwargs):
                return []

            def create(self, values):
                record = SnapshotRecord(deepcopy(values))
                self.created.append(record)
                return record

        action = SimpleNamespace(res_model="project.project")
        menu = SimpleNamespace(
            id=7,
            _name="ir.ui.menu",
            action=action,
            get_external_id=lambda: {},
        )
        menu_model = SimpleNamespace(
            sudo=lambda: menu_model,
            browse=lambda menu_id: menu if menu_id == 7 else SimpleNamespace(exists=lambda: False),
        )

        menu.exists = lambda: menu

        class Env:
            cr = SimpleNamespace(dbname="product_db", savepoint=nullcontext)
            context = {}

            def __getitem__(self, model_name):
                if model_name == "ir.ui.menu":
                    return menu_model
                raise KeyError(model_name)

            def ref(self, *args, **kwargs):
                return menu

        service = TARGET.EditionReleaseSnapshotService(env=Env())
        model = SnapshotModel()
        service._model = lambda: model
        service._model_registered = lambda model_name: model_name in {
            "ir.ui.menu",
            "project.project",
        }
        service.now = lambda: "2026-11-20 00:00:00"
        service.policy_service.resolve_policy_identity = lambda **kwargs: (
            "construction.standard",
            "construction",
            "standard",
        )
        service.policy_service.get_policy = lambda **kwargs: deepcopy(policy)
        service.policy_service.center_index = lambda payload: {
            "centers": [],
            "by_menu": {},
        }
        service._default_requested_role_context = lambda **kwargs: {
            "role_code": "owner",
            "source": "explicit",
        }
        service.delivery_engine = SimpleNamespace(
            build=lambda **kwargs: {
                "product_key": "construction.standard",
                "base_product_key": "construction",
                "edition_key": "standard",
                "nav": [],
                "route_authority": {
                    "primary_actions": [],
                    "role_home_actions": [],
                    "contextual_actions": [],
                    "admin_actions": [],
                    "denied_actions": [],
                    "menu_containers": [],
                },
                "capabilities": [],
                "scenes": [],
                "meta": {},
            }
        )
        service.promotion_service = SimpleNamespace(
            promote_to_approved=lambda record_id, **kwargs: {},
            promote_to_released=lambda record_id, **kwargs: model.created[0].to_runtime_dict(),
        )

        with patch.object(COMPOSITION, "normalize_product_policy_for_env", side_effect=lambda env, row: deepcopy(row)), patch.object(
            COMPOSITION,
            "call_extension_hook_first",
            return_value=composition,
        ):
            result = service.freeze_release_surface(
                product_key="construction.standard",
                version="v2",
            )

        self.assertEqual(result["id"], 91)
        self.assertEqual(len(model.created), 1)
        frozen_policy = model.created[0].values["snapshot_json"]["policy"]
        self.assertEqual(
            frozen_policy["business_scene_composition"],
            composition,
        )
        self.assertEqual(frozen_policy["menu_groups"], [])

    def test_numeric_scene_reference_rejects_cross_database_source(self):
        class Env:
            cr = SimpleNamespace(dbname="execution_db")

            def __getitem__(self, model_name):
                raise KeyError(model_name)

        service = TARGET.EditionReleaseSnapshotService(env=Env())
        service._model_registered = lambda model_name: model_name == "ir.ui.menu"

        check = service._business_scene_composition_check({
            "business_scene_composition": {
                "schema": "construction.scenario_product_surface.v2",
                "centers": [{
                    "key": "construction.center.project",
                    "name": "Project",
                    "sequence": 20,
                    "scenarios": ["project"],
                }],
                "source_db": "catalog_db",
                "scenarios": [{
                    "key": "project",
                    "active": True,
                    "bindings": [{
                        "menu_key": "menu:21",
                        "menu_id": 21,
                        "center_key": "construction.center.project",
                        "source_db": "catalog_db",
                    }],
                }],
            },
        })

        self.assertTrue(check["blocking"])
        self.assertEqual(check["issues"][0]["code"], "BUSINESS_SCENE_MENU_UNRESOLVED")

    def test_cross_database_stable_xmlid_uses_source_validation(self):
        class Env:
            cr = SimpleNamespace(dbname="sc_platform_control")
            context = {}

            def __getitem__(self, model_name):
                raise KeyError(model_name)

        service = TARGET.EditionReleaseSnapshotService(env=Env())
        service._model_registered = lambda model_name: model_name == "ir.ui.menu"
        check = service._business_scene_composition_check(
            {
                "business_scene_composition": {
                    "schema": "construction.scenario_product_surface.v2",
                    "centers": [{
                        "key": "construction.center.project",
                        "name": "Project",
                        "sequence": 20,
                        "scenarios": ["project.initiation"],
                    }],
                    "source_db": "sc_dev_demo",
                    "scenarios": [{
                        "key": "project.initiation",
                        "active": True,
                        "bindings": [{
                            "menu_key": "smart_construction_core.menu_sc_project_initiation",
                            "center_key": "construction.center.project",
                            "source_db": "sc_dev_demo",
                        }],
                    }],
                },
            },
            published_pages=[{
                "menu_xmlid": "smart_construction_core.menu_sc_project_initiation",
                "scene_key": "project.initiation",
                "route": "",
                "action_id": 0,
            }],
        )
        self.assertFalse(check["blocking"], check["issues"])
        self.assertEqual(check["ready_binding_count"], 1)

    def test_actionless_scene_entry_is_a_valid_business_composition_page(self):
        menu = SimpleNamespace(
            id=10,
            action=False,
            _name="ir.ui.menu",
            get_external_id=lambda: {10: "smart_construction_core.menu_sc_workspace_home"},
        )
        env = SimpleNamespace(
            cr=SimpleNamespace(dbname="sc_dev_demo"),
            context={},
            ref=lambda xmlid, raise_if_not_found=False: menu,
        )
        service = TARGET.EditionReleaseSnapshotService(env=env)
        service._model_registered = lambda model_name: model_name == "ir.ui.menu"
        check = service._business_scene_composition_check(
            {
                "business_scene_composition": {
                    "schema": "construction.scenario_product_surface.v2",
                    "centers": [{
                        "key": "workspace.home.workbench",
                        "name": "Workbench",
                        "sequence": 10,
                        "scenarios": ["work.my_queue"],
                    }],
                    "source_db": "sc_dev_demo",
                    "scenarios": [{
                        "key": "work.my_queue",
                        "active": True,
                        "bindings": [{
                            "menu_key": "smart_construction_core.menu_sc_workspace_home",
                            "menu_id": 10,
                            "center_key": "workspace.home.workbench",
                            "source_db": "sc_dev_demo",
                        }],
                    }],
                },
            },
            published_pages=[{
                "menu_xmlid": "smart_construction_core.menu_sc_workspace_home",
                "scene_key": "workspace.home",
                "route": "",
                "action_id": 0,
            }],
        )
        self.assertFalse(check["blocking"], check["issues"])
        self.assertEqual(check["ready_binding_count"], 1)

    def test_platform_direct_page_has_explicit_composition_ownership(self):
        workspace = SimpleNamespace(
            id=10,
            action=False,
            _name="ir.ui.menu",
            get_external_id=lambda: {
                10: "smart_construction_core.menu_sc_workspace_home"
            },
        )
        config_action = SimpleNamespace(
            id=20,
            res_model="sc.product.scenario",
        )
        config = SimpleNamespace(
            id=11,
            action=config_action,
            _name="ir.ui.menu",
            get_external_id=lambda: {
                11: "smart_construction_core.menu_sc_product_scenario_business_config"
            },
        )
        menus = {
            workspace.get_external_id()[workspace.id]: workspace,
            config.get_external_id()[config.id]: config,
        }
        env = SimpleNamespace(
            cr=SimpleNamespace(dbname="sc_dev_demo"),
            context={},
            ref=lambda xmlid, raise_if_not_found=False: menus.get(xmlid),
        )
        service = TARGET.EditionReleaseSnapshotService(env=env)
        service._model_registered = lambda model_name: model_name in {
            "ir.ui.menu",
            "sc.product.scenario",
        }
        composition = {
            "schema": "construction.scenario_product_surface.v2",
            "centers": [{
                "key": "workspace.home.workbench",
                "name": "Workbench",
                "sequence": 10,
                "scenarios": ["work.my_queue"],
            }],
            "source_db": "sc_dev_demo",
            "scenarios": [{
                "key": "work.my_queue",
                "active": True,
                "bindings": [{
                    "menu_key": "smart_construction_core.menu_sc_workspace_home",
                    "menu_id": 10,
                    "center_key": "workspace.home.workbench",
                    "source_db": "sc_dev_demo",
                }],
            }],
            "direct_platform_pages": [{
                "menu_xmlid": "smart_construction_core.menu_sc_product_scenario_business_config",
                "menu_id": 11,
                "center_key": "configuration",
                "kind": "platform_initialization",
                "source_db": "sc_dev_demo",
            }],
        }
        check = service._business_scene_composition_check(
            {"business_scene_composition": composition},
            published_pages=[{
                "menu_xmlid": "smart_construction_core.menu_sc_product_scenario_business_config",
                "action_id": 20,
                "res_model": "sc.product.scenario",
                "entry_target_policy": "native_action",
            }],
        )
        self.assertFalse(check["blocking"], check["issues"])
        self.assertEqual(check["direct_platform_page_count"], 1)
        self.assertEqual(check["unassigned_page_count"], 0)

    def test_direct_platform_page_without_declaration_stays_unassigned(self):
        action = SimpleNamespace(id=20, res_model="sc.product.scenario")
        config = SimpleNamespace(
            id=11,
            action=action,
            _name="ir.ui.menu",
            get_external_id=lambda: {
                11: "smart_construction_core.menu_sc_product_scenario_business_config"
            },
        )
        env = SimpleNamespace(
            cr=SimpleNamespace(dbname="sc_dev_demo"),
            context={},
            ref=lambda xmlid, raise_if_not_found=False: (
                config
                if xmlid
                == "smart_construction_core.menu_sc_product_scenario_business_config"
                else None
            ),
        )
        service = TARGET.EditionReleaseSnapshotService(env=env)
        service._model_registered = lambda model_name: model_name in {
            "ir.ui.menu",
            "sc.product.scenario",
        }
        check = service._business_scene_composition_check(
            {
                "business_scene_composition": {
                    "schema": "construction.scenario_product_surface.v2",
                    "centers": [{
                        "key": "construction.center.project",
                        "name": "Project",
                        "sequence": 20,
                        "scenarios": ["project.initiation"],
                    }],
                    "source_db": "sc_dev_demo",
                    "scenarios": [{
                        "key": "project.initiation",
                        "active": True,
                        "bindings": [{
                            "menu_key": "smart_construction_core.menu_sc_project_initiation",
                            "menu_id": 10,
                            "center_key": "construction.center.project",
                            "source_db": "sc_dev_demo",
                        }],
                    }],
                },
            },
            published_pages=[{
                "menu_xmlid": "smart_construction_core.menu_sc_product_scenario_business_config",
                "action_id": 20,
                "res_model": "sc.product.scenario",
                "entry_target_policy": "native_action",
            }],
        )
        self.assertTrue(check["blocking"])
        self.assertIn(
            "BUSINESS_SCENE_PAGE_UNASSIGNED",
            [row["code"] for row in check["issues"]],
        )

    def test_release_requires_every_published_page_to_belong_to_a_scenario(self):
        service = TARGET.EditionReleaseSnapshotService(env={})
        check = service._business_scene_composition_check(
            {
                "business_scene_composition": {
                    "schema": "construction.scenario_product_surface.v2",
                    "centers": [{
                        "key": "construction.center.project",
                        "name": "Project",
                        "sequence": 20,
                        "scenarios": ["project.management"],
                    }],
                    "source_db": "product_db",
                    "scenarios": [{
                        "key": "project.management",
                        "active": True,
                        "bindings": [{
                            "menu_key": "menu.project",
                            "menu_id": 10,
                            "center_key": "construction.center.project",
                            "source_db": "product_db",
                        }],
                    }],
                },
            },
            published_pages=[
                {"menu_xmlid": "menu.project"},
                {"menu_xmlid": "menu.unassigned"},
            ],
        )

        self.assertTrue(check["blocking"])
        self.assertEqual(check["published_page_count"], 2)
        self.assertEqual(check["scenario_bound_page_count"], 1)
        self.assertEqual(check["unassigned_page_count"], 1)
        self.assertIn(
            "BUSINESS_SCENE_PAGE_UNASSIGNED",
            [row["code"] for row in check["issues"]],
        )

    def test_action_menu_with_fake_scene_key_blocks_release(self):
        service = TARGET.EditionReleaseSnapshotService(env={})
        check = service._target_integrity_check(
            [
                {
                    "page_key": "smart_construction_core.menu_sc_workbench_my_todo_fact",
                    "label": "我的待办",
                    "route": "/a/640?menu_id=471",
                    "scene_key": "smart_construction_core.menu_sc_workbench_my_todo_fact",
                    "menu_id": 471,
                    "action_id": 640,
                    "menu_xmlid": "smart_construction_core.menu_sc_workbench_my_todo_fact",
                    "res_model": "sc.workbench.item",
                }
            ]
        )

        self.assertTrue(check.get("blocking"))
        self.assertEqual(check.get("status"), "fail")
        self.assertEqual(((check.get("issues") or [{}])[0]).get("code"), "ACTION_MENU_HAS_SCENE_KEY")

    def test_action_menu_with_compatibility_target_passes(self):
        service = TARGET.EditionReleaseSnapshotService(env={})
        check = service._target_integrity_check(
            [
                {
                    "page_key": "smart_construction_core.menu_sc_workbench_my_todo_fact",
                    "label": "我的待办",
                    "route": "/a/640?menu_id=471",
                    "scene_key": "",
                    "menu_id": 471,
                    "action_id": 640,
                    "menu_xmlid": "smart_construction_core.menu_sc_workbench_my_todo_fact",
                    "res_model": "sc.workbench.item",
                }
            ]
        )

        self.assertFalse(check.get("blocking"))
        self.assertEqual(check.get("status"), "pass")
        self.assertEqual(check.get("issue_count"), 0)

    def test_action_menu_keeps_action_target_when_scene_association_exists(self):
        service = TARGET.EditionReleaseSnapshotService(env={})
        pages = service._draft_pages_from_policy(
            {
                "product_key": "construction.standard",
                "access_level": "public",
                "menu_groups": [
                    {
                        "group_label": "\u884c\u653f\u4e2d\u5fc3",
                        "menus": [
                            {
                                "page_key": "smart_construction_core.menu_sc_organization_department",
                                "menu_key": "smart_construction_core.menu_sc_organization_department",
                                "menu_xmlid": "smart_construction_core.menu_sc_organization_department",
                                "label": "\u90e8\u95e8\u7ba1\u7406",
                                "route": "/a/802?menu_id=427",
                                "menu_id": 427,
                                "action_id": 802,
                                "res_model": "hr.department",
                                "target_scene_key": "enterprise.department",
                            }
                        ],
                    }
                ],
            }
        )

        self.assertEqual(len(pages), 1)
        self.assertEqual(pages[0].get("scene_key"), "")
        self.assertEqual(pages[0].get("route"), "/a/802?menu_id=427")
        check = service._target_integrity_check(pages)
        self.assertFalse(check.get("blocking"))
        self.assertEqual(check.get("issue_count"), 0)


    def test_declared_scene_entry_projects_scene_key(self):
        service = TARGET.EditionReleaseSnapshotService(env={})
        pages = service._draft_pages_from_policy(
            {
                "product_key": "construction.standard",
                "access_level": "public",
                "menu_groups": [
                    {
                        "group_label": "\u5de5\u4f5c\u53f0",
                        "menus": [
                            {
                                "page_key": "smart_construction_core.menu_sc_workspace_home",
                                "menu_key": "smart_construction_core.menu_sc_workspace_home",
                                "menu_xmlid": "smart_construction_core.menu_sc_workspace_home",
                                "label": "\u89d2\u8272\u9996\u9875",
                                "route": "/s/workspace.home",
                                "menu_id": 1004,
                                "action_id": 0,
                                "entry_target_policy": "scene_entry",
                                "target_scene_key": "workspace.home",
                            }
                        ],
                    }
                ],
            }
        )

        self.assertEqual(len(pages), 1)
        self.assertEqual(pages[0].get("scene_key"), "workspace.home")
        check = service._target_integrity_check(pages)
        self.assertFalse(check.get("blocking"))
        self.assertEqual(check.get("issue_count"), 0)


if __name__ == "__main__":
    unittest.main()
