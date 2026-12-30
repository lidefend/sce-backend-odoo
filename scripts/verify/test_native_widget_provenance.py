from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
ADDON_ROOT = ROOT / "addons/smart_core"
if str(ADDON_ROOT) not in sys.path:
    sys.path.insert(0, str(ADDON_ROOT))

from core.contract_runtime import semantic_resolver  # noqa: E402
from core.native_widget_profile import (  # noqa: E402
    WIDGET_SOURCE_COMPATIBILITY,
    WIDGET_SOURCE_MODEL_DERIVED,
    WIDGET_SOURCE_NATIVE_EXPLICIT,
    build_widget_provenance,
    resolve_widget_contract,
    widget_source_and_value,
)


class NativeWidgetProvenanceTest(unittest.TestCase):
    def test_native_existing_collection_semantics(self):
        from core.contract_runtime.native_widget_contract import project_native_field_widget_contract
        from core.unified_page_contract_v2_assembler import _field_widget
        token = "many2many_checkboxes"
        field = dict(name="target_ids", type="many2many", relation="x.target",
                     widget=token, widget_source="native_explicit")
        widget = _field_widget(field, layout_type="form")
        self.assertEqual(widget["widgetType"], "table")
        self.assertEqual(widget["componentConfig"]["nativeWidget"], token)
        self.assertEqual(widget["semanticType"], "relation_collection")
        self.assertEqual(project_native_field_widget_contract(
            field_type="many2many", native_widget_type=token,
        )["semanticType"], "relation_collection")

        def project(native, kind="many2many"):
            return project_native_field_widget_contract(
                field_type=kind, native_widget_type=native, legacy_descriptor={**field, "type": kind},
            )
        self.assertEqual(project(token)["semanticType"], "relation_collection")
        self.assertEqual(project(token)["nativeWidgetType"], token)
        self.assertEqual(project(token + "_other")["semanticType"], "unsupported_native_widget")
        with self.assertRaisesRegex(ValueError, "FIELD_TYPE_MISMATCH"):
            project(token, "many2one")

    def test_bare_widget_metadata_never_becomes_native_fact(self):
        source, native, declared = widget_source_and_value({
            "widget": "input",
            "widget_source": WIDGET_SOURCE_MODEL_DERIVED,
        })
        self.assertEqual(source, WIDGET_SOURCE_MODEL_DERIVED)
        self.assertEqual(native, "")
        self.assertEqual(declared, "input")

        provenance = build_widget_provenance({
            "widget": "input",
            "widget_source": WIDGET_SOURCE_MODEL_DERIVED,
        }, resolved_widget_type="input")
        self.assertEqual(provenance["widgetSource"], WIDGET_SOURCE_MODEL_DERIVED)
        self.assertEqual(provenance["nativeWidget"], "")
        self.assertEqual(provenance["resolutionStatus"], "not_applicable")

    def test_unmarked_widget_is_compatibility_not_native(self):
        provenance = build_widget_provenance({"widget": "daterange"}, resolved_widget_type="date")
        self.assertEqual(provenance["widgetSource"], WIDGET_SOURCE_COMPATIBILITY)
        self.assertEqual(provenance["nativeWidget"], "")

    def test_explicit_supported_widget_preserves_native_identity(self):
        field = {
            "widget": "daterange",
            "widget_source": WIDGET_SOURCE_NATIVE_EXPLICIT,
            "type": "date",
        }
        resolution = resolve_widget_contract(
            field,
            resolved_widget_type="date",
            semantic_widget_type=semantic_resolver.semantic_widget_type("daterange", "date"),
        )
        self.assertEqual(resolution["provenance"]["nativeWidget"], "daterange")
        self.assertEqual(resolution["provenance"]["widgetSource"], WIDGET_SOURCE_NATIVE_EXPLICIT)
        self.assertEqual(resolution["provenance"]["resolutionStatus"], "ready")
        self.assertEqual(resolution["semantic"], "date")
        self.assertNotIn("componentKey", resolution)

    def test_unknown_explicit_widget_fails_closed(self):
        field = {
            "widget": "future_editor",
            "widget_source": WIDGET_SOURCE_NATIVE_EXPLICIT,
            "type": "char",
        }
        resolution = resolve_widget_contract(
            field,
            resolved_widget_type="input",
            semantic_widget_type="input",
        )
        self.assertEqual(resolution["provenance"]["widgetSource"], WIDGET_SOURCE_NATIVE_EXPLICIT)
        self.assertEqual(resolution["provenance"]["resolutionStatus"], "unsupported")
        self.assertEqual(resolution["provenance"]["reasonCode"], "NATIVE_WIDGET_UNRECOGNIZED")
        self.assertEqual(resolution["semantic"], "unsupported_native_widget")
        self.assertNotIn("componentKey", resolution)

    def test_declared_unsupported_widget_uses_fail_closed_path(self):
        for widget, reason in (
            ("domain", "NATIVE_WIDGET_DOMAIN_EDITOR_UNSUPPORTED"),
            ("tier_validation", "NATIVE_WIDGET_QWEB_RENDERER_UNSUPPORTED"),
        ):
            with self.subTest(widget=widget):
                resolution = resolve_widget_contract(
                    {
                        "widget": widget,
                        "widget_source": WIDGET_SOURCE_NATIVE_EXPLICIT,
                        "type": "char",
                    },
                    resolved_widget_type="input",
                    semantic_widget_type="input",
                )
                self.assertEqual(resolution["provenance"]["resolutionStatus"], "unsupported")
                self.assertEqual(resolution["provenance"]["reasonCode"], reason)
                self.assertEqual(resolution["semantic"], "unsupported_native_widget")
                self.assertNotIn("componentKey", resolution)

    def test_fallback_widget_is_explicit_but_not_fail_closed(self):
        resolution = resolve_widget_contract(
            {
                "widget": "handle",
                "widget_source": WIDGET_SOURCE_NATIVE_EXPLICIT,
                "type": "integer",
            },
            resolved_widget_type="number",
            semantic_widget_type="number",
        )
        self.assertEqual(resolution["provenance"]["resolutionStatus"], "fallback")
        self.assertEqual(
            resolution["provenance"]["reasonCode"],
            "NATIVE_WIDGET_GENERIC_VISUAL_FALLBACK",
        )
        self.assertEqual(resolution["semantic"], "number")
        self.assertNotIn("componentKey", resolution)

    def test_project_task_center_widgets_publish_generic_fallbacks(self):
        for widget, field_type, resolved_type, semantic in (
            ("name_with_subtask_count", "char", "input", "text"),
            ("priority", "selection", "select", "choice"),
            ("remaining_days", "date", "date", "date"),
            ("remaining_days", "datetime", "datetime", "datetime"),
        ):
            with self.subTest(widget=widget, field_type=field_type):
                resolution = resolve_widget_contract(
                    {
                        "widget": widget,
                        "widget_source": WIDGET_SOURCE_NATIVE_EXPLICIT,
                        "type": field_type,
                    },
                    resolved_widget_type=resolved_type,
                    semantic_widget_type=resolved_type,
                )
                self.assertEqual(resolution["provenance"]["resolutionStatus"], "fallback")
                self.assertEqual(
                    resolution["provenance"]["reasonCode"],
                    "NATIVE_WIDGET_GENERIC_VISUAL_FALLBACK",
                )
                self.assertEqual(resolution["semantic"], semantic)
                self.assertNotIn("componentKey", resolution)

    def test_common_base_odoo_field_widgets_publish_generic_semantics(self):
        for widget, field_type, resolved_type, semantic in (
            ("boolean_favorite", "boolean", "boolean", "boolean"),
            ("text", "char", "input", "text"),
        ):
            with self.subTest(widget=widget):
                resolution = resolve_widget_contract(
                    {
                        "widget": widget,
                        "widget_source": WIDGET_SOURCE_NATIVE_EXPLICIT,
                        "type": field_type,
                    },
                    resolved_widget_type=resolved_type,
                    semantic_widget_type=resolved_type,
                )
                self.assertEqual(resolution["provenance"]["resolutionStatus"], "ready")
                self.assertEqual(resolution["semantic"], semantic)
                self.assertNotIn("componentKey", resolution)

    def test_every_observed_repository_widget_has_a_declared_status(self):
        inventory = json.loads(
            (ROOT / "docs/audit/native-scene-01/inventories/native_view_inventory.json").read_text(
                encoding="utf-8"
            )
        )
        observed = inventory["summary"]["unique_widgets"]
        missing = [widget for widget in observed if widget not in semantic_resolver.NATIVE_WIDGET_STATUS]
        self.assertEqual(missing, [])


if __name__ == "__main__":
    unittest.main()
