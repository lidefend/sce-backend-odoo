from __future__ import annotations

import importlib.util
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
PATH = ROOT / "scripts/audit/generate_frontend_component_driver_takeover_inventory.py"
SPEC = importlib.util.spec_from_file_location("component_takeover", PATH)
assert SPEC and SPEC.loader
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class ComponentDriverTakeoverInventoryTest(unittest.TestCase):
    def test_new_frontend_source_changes_inventory_input_digest(self) -> None:
        with tempfile.TemporaryDirectory(prefix=".component-takeover-test-", dir=ROOT) as raw_root:
            source_root = Path(raw_root)
            (source_root / "existing.ts").write_text("export const existing = true;\n", encoding="utf-8")
            with patch.object(MODULE, "WEB", source_root):
                before_sources = MODULE.sources()
                before_digest = MODULE.digest(before_sources)
                (source_root / "new-source.ts").write_text("export const added = true;\n", encoding="utf-8")
                after_sources = MODULE.sources()
                after_digest = MODULE.digest(after_sources)
        self.assertEqual(len(after_sources), len(before_sources) + 1)
        self.assertNotEqual(before_digest, after_digest)

    def test_catalog_is_bound_to_installed_official_version(self) -> None:
        report = MODULE.build_inventory()
        self.assertEqual(report["authority"]["lockedVersion"], "1.20.5")
        self.assertEqual(report["summary"]["officialComponents"], len(MODULE.official_components()))

    def test_takeover_scope_is_not_claimed_repository_wide(self) -> None:
        report = MODULE.build_inventory()
        self.assertEqual(
            report["scope"],
            "frontend/apps/web/src production sources except the design-system adapter layer",
        )
        self.assertEqual(
            report["scopeExclusions"],
            [{
                "path": "frontend/packages/ui/src",
                "reason": "The legacy @sc/ui Scene primitives and TDesign driver imports remain outside the FE-RENDERER-V1 apps/web takeover count.",
            }],
        )

    def test_all_required_drivers_are_explicitly_assessed(self) -> None:
        report = MODULE.build_inventory()
        required = {row["officialComponent"] for row in report["components"] if row["requiredForCurrentProduct"]}
        self.assertEqual(required, MODULE.REQUIRED_DRIVERS)
        self.assertTrue(all(row["status"] in {"adapter_present", "adapter_unconsumed", "bridge_only", "missing"} for row in report["components"] if row["requiredForCurrentProduct"]))

    def test_business_sources_cannot_import_tdesign_directly(self) -> None:
        report = MODULE.build_inventory()
        self.assertEqual(report["directLibraryImportBypasses"], [])

    def test_adapter_attribution_does_not_use_unrelated_sc_tags(self) -> None:
        with tempfile.TemporaryDirectory(prefix=".component-takeover-attribution-", dir=ROOT) as raw_root:
            source_root = Path(raw_root)
            design = source_root / "components" / "design-system"
            design.mkdir(parents=True)
            (design / "ScButton.vue").write_text(
                "<template><TDesignButton /><ScInput /></template>\n",
                encoding="utf-8",
            )
            consumer = source_root / "components" / "RawButton.vue"
            consumer.write_text(
                "<template><ScButton /><TDesignButton /><ScInput /></template>\n",
                encoding="utf-8",
            )
            with patch.object(MODULE, "WEB", source_root):
                report = MODULE.build_inventory()
        button = next(row for row in report["components"] if row["officialComponent"] == "button")
        raw_source = button["adapterSources"]
        raw_row = next(row for row in raw_source if row["source"].endswith("RawButton.vue"))
        self.assertEqual(raw_row["semanticAdapters"], [])
        self.assertEqual(button["adapterKeys"], ["ScButton"])
        self.assertIn(
            {"officialComponent": "button", "source": raw_row["source"]},
            report["bridgeBehaviorBypasses"],
        )

    def test_native_feedback_uses_adapter_and_professional_select_remains_visible(self) -> None:
        report = MODULE.build_inventory()
        pairs = {(row["officialComponent"], row["source"]) for row in report["bridgeBehaviorBypasses"]}
        self.assertNotIn((
            "alert",
            "frontend/apps/web/src/components/template/NativeNodeComponent.vue",
        ), pairs)
        self.assertIn((
            "select",
            "frontend/apps/web/src/components/professional-fields/ProfessionalManyToManySelect.vue",
        ), pairs)

    def test_completion_rule_cannot_hide_unassessed_raw_behavior(self) -> None:
        report = MODULE.build_inventory()
        self.assertEqual(report["rawBehaviorSurfaces"], [])
        self.assertIn("unassessedRawBehaviorSurfaces=0", report["completionRule"])
        self.assertIn("adapter_unconsumed=0", report["completionRule"])

    def test_semantically_rejected_drivers_have_explicit_architecture_decisions(self) -> None:
        report = MODULE.build_inventory()
        rows = {row["officialComponent"]: row for row in report["components"]}
        for component in ("popconfirm", "switch", "time-picker", "auto-complete", "steps"):
            self.assertFalse(rows[component]["requiredForCurrentProduct"])
            self.assertNotEqual(rows[component]["requirementDecision"], "not required by current formal product semantics")
        # The two drivers below were dropped from REQUIRED_DRIVERS, so their
        # decision text is the only place the contract boundary is recorded.
        self.assertIn("ScRelationField", MODULE.NOT_REQUIRED_DECISIONS["auto-complete"])
        self.assertIn("frontend_professional_workflow_guard.py", MODULE.NOT_REQUIRED_DECISIONS["steps"])

    def test_published_completion_rule_is_evaluated_and_clean(self) -> None:
        report = MODULE.build_inventory()
        self.assertEqual(MODULE.completion_rule_failures(report), [])
        for condition in MODULE.COMPLETION_RULE_CONDITIONS:
            self.assertIn(f"{condition[0]}=0", report["completionRule"])
        self.assertIn("directLibraryImportBypasses=0", report["completionRule"])
        self.assertIn("unassessedRawBehaviorSurfaces=0", report["completionRule"])

    def test_required_driver_without_consumer_fails_the_completion_rule(self) -> None:
        # Negative case: the exact regression this gate exists for.  Re-adding a
        # required driver whose official adapter no surface consumes must fail,
        # instead of passing because the JSON merely stayed current.
        with patch.object(MODULE, "REQUIRED_DRIVERS", MODULE.REQUIRED_DRIVERS | {"steps"}):
            report = MODULE.build_inventory()
            rows = {row["officialComponent"]: row for row in report["components"]}
            self.assertEqual(rows["steps"]["status"], "adapter_unconsumed")
            failures = MODULE.completion_rule_failures(report)
        self.assertTrue(any("adapter_unconsumed" in failure for failure in failures), failures)

    def test_unassessed_takeover_is_derived_from_rows_not_hardcoded(self) -> None:
        # Negative case: a required driver that is not fully adopted and owns no
        # capability assessment must be counted, not published as zero.
        with patch.object(MODULE, "REQUIRED_DRIVERS", MODULE.REQUIRED_DRIVERS | {"steps"}):
            report = MODULE.build_inventory()
        self.assertEqual(report["summary"]["unassessedRequiredTakeovers"], 1)
        report = MODULE.build_inventory()
        self.assertEqual(report["summary"]["unassessedRequiredTakeovers"], 0)

    def test_affected_public_capabilities_and_takeovers_are_explicitly_assessed(self) -> None:
        report = MODULE.build_inventory()
        assessments = {row["officialComponent"]: row for row in report["capabilityAssessments"]}
        self.assertEqual(set(assessments), {"dialog", "drawer", "select", "date-picker", "table"})
        self.assertEqual(assessments["date-picker"]["takeover"], "none")
        for component in ("dialog", "drawer", "select", "table"):
            self.assertEqual(assessments[component]["takeover"], "retained_required")
            self.assertTrue(assessments[component]["reason"])
            self.assertTrue(assessments[component]["verification"])
        self.assertEqual(report["summary"]["unassessedRequiredTakeovers"], 0)
        self.assertIn("unassessedRequiredTakeovers=0", report["completionRule"])

    def test_raw_behavior_surface_inside_p3_administration_is_evaluated(self) -> None:
        # Negative case: P3 low-code administration is a production surface
        # too.  Excluding it published unassessedRawBehaviorSurfaces=0 while
        # SceneHealthView and BusinessConfigChangeSetPanel still rendered a
        # native <details> disclosure on screen.
        with tempfile.TemporaryDirectory(prefix=".component-takeover-p3-", dir=ROOT) as raw_root:
            source_root = Path(raw_root)
            panel = source_root / "views" / "businessConfigSurface" / "RawPanel.vue"
            panel.parent.mkdir(parents=True)
            panel.write_text(
                "<template><details><summary>x</summary>y</details></template>\n",
                encoding="utf-8",
            )
            prefix = panel.parent.relative_to(ROOT).as_posix() + "/"
            with patch.object(MODULE, "WEB", source_root), patch.object(MODULE, "P3_PREFIXES", (prefix,)):
                report = MODULE.build_inventory()
                failures = MODULE.completion_rule_failures(report)
        surfaces = report["rawBehaviorSurfaces"]
        self.assertEqual(len(surfaces), 1, surfaces)
        self.assertEqual(surfaces[0]["productLayer"], "P3")
        self.assertIn("details", surfaces[0]["rawBehaviorTags"])
        self.assertTrue(any("unassessedRawBehaviorSurfaces=1" in failure for failure in failures), failures)

    def test_native_confirmation_api_is_a_raw_behavior_surface(self) -> None:
        # Negative case: window.confirm bypasses the governed confirmation
        # dialog authority the repository uses everywhere else.
        with tempfile.TemporaryDirectory(prefix=".component-takeover-confirm-", dir=ROOT) as raw_root:
            source_root = Path(raw_root)
            view = source_root / "views" / "NativeConfirmView.vue"
            view.parent.mkdir(parents=True)
            view.write_text(
                "<script setup lang=\"ts\">export function run(){ return window.confirm('go?'); }</script>\n",
                encoding="utf-8",
            )
            with patch.object(MODULE, "WEB", source_root):
                report = MODULE.build_inventory()
                failures = MODULE.completion_rule_failures(report)
        surfaces = report["rawBehaviorSurfaces"]
        self.assertEqual(len(surfaces), 1, surfaces)
        self.assertIn("window.confirm", surfaces[0]["rawBehaviorTags"])
        self.assertTrue(any("unassessedRawBehaviorSurfaces=1" in failure for failure in failures), failures)

    def test_native_prompt_api_in_typescript_is_a_raw_behavior_surface(self) -> None:
        # Negative case: source suffixes are part of the inventory input set,
        # so an API call in a TypeScript helper must be scanned too.
        with tempfile.TemporaryDirectory(prefix=".component-takeover-ts-prompt-", dir=ROOT) as raw_root:
            source_root = Path(raw_root)
            helper = source_root / "services" / "NativePrompt.ts"
            helper.parent.mkdir(parents=True)
            helper.write_text(
                "export function run(){ return window.prompt('reason'); }\n",
                encoding="utf-8",
            )
            with patch.object(MODULE, "WEB", source_root):
                report = MODULE.build_inventory()
                failures = MODULE.completion_rule_failures(report)
        surfaces = report["rawBehaviorSurfaces"]
        self.assertEqual(len(surfaces), 1, surfaces)
        self.assertTrue(surfaces[0]["source"].endswith("/services/NativePrompt.ts"))
        self.assertIn("window.prompt", surfaces[0]["rawBehaviorTags"])
        self.assertTrue(any("unassessedRawBehaviorSurfaces=1" in failure for failure in failures), failures)

    def test_driver_family_aliases_include_radio_group_and_layout_parts(self) -> None:
        report = MODULE.build_inventory()
        rows = {row["officialComponent"]: row for row in report["components"]}
        self.assertIn("ScRadioGroup", rows["radio"]["adapterKeys"])
        self.assertIn("ScRadio", rows["radio"]["adapterKeys"])
        self.assertTrue({"ScLayout", "ScAside", "ScHeader", "ScContent", "ScFooter"}.issubset(rows["layout"]["adapterKeys"]))

    def test_design_system_adapter_layer_may_own_native_elements(self) -> None:
        # Positive control: the design-system layer exists to realise a
        # primitive, so a native element there is the takeover, not a gap.
        with tempfile.TemporaryDirectory(prefix=".component-takeover-ds-", dir=ROOT) as raw_root:
            source_root = Path(raw_root)
            primitive = source_root / "components" / "design-system" / "ScRaw.vue"
            primitive.parent.mkdir(parents=True)
            primitive.write_text("<template><button>x</button></template>\n", encoding="utf-8")
            with patch.object(MODULE, "WEB", source_root):
                report = MODULE.build_inventory()
        self.assertEqual(report["rawBehaviorSurfaces"], [])


if __name__ == "__main__":
    unittest.main()
