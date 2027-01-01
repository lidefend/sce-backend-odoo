#!/usr/bin/env python3
from __future__ import annotations

import importlib.util
import copy
import hashlib
import re
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
MODULE_PATH = ROOT / "scripts/audit/generate_frontend_rendering_detail_inventory.py"
SPEC = importlib.util.spec_from_file_location("rendering_detail_inventory", MODULE_PATH)
assert SPEC and SPEC.loader
INVENTORY = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(INVENTORY)


class FrontendRenderingDetailInventoryTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.report = INVENTORY.build_inventory()
        cls.by_source = {item["source"]: item for item in cls.report["surfaces"]}

    def test_status_vocabulary_is_closed(self) -> None:
        self.assertEqual(set(self.report["statusVocabulary"]), INVENTORY.STATUS_VALUES)
        self.assertTrue(all(item["status"] in INVENTORY.STATUS_VALUES for item in self.report["surfaces"]))

    def test_unowned_relevant_surface_fails_closed_as_gap(self) -> None:
        status, _ = INVENTORY.classify("frontend/apps/web/src/components/UnknownSurface.vue", "loading <button>")
        self.assertEqual(status, "gap")

    def test_next_batch_sources_have_machine_proven_completion(self) -> None:
        self.assertGreaterEqual(len(INVENTORY.NEXT_BATCH_GAPS), 8)
        for source in INVENTORY.NEXT_BATCH_GAPS:
            self.assertIn(source, self.by_source)
            self.assertEqual(self.by_source[source]["status"], "governed_composite")
            self.assertEqual(self.by_source[source]["targetBatch"], "p0-inline-full-state-completion-v1")

    def test_collection_batch_sources_have_machine_proven_completion(self) -> None:
        batch = "p0-collection-state-control-completion-v1"
        sources = INVENTORY.BATCH_BINDINGS[batch]
        self.assertEqual(len(sources), 19)
        for source in sources:
            self.assertIn(source, self.by_source)
            self.assertEqual(self.by_source[source]["status"], "governed_composite")
            self.assertEqual(self.by_source[source]["targetBatch"], batch)

    def test_navigation_hierarchy_sources_have_machine_proven_completion(self) -> None:
        batch = "p0-navigation-hierarchy-composite-completion-v1"
        sources = INVENTORY.BATCH_BINDINGS[batch]
        self.assertEqual(len(sources), 11)
        for source in sources:
            self.assertEqual(self.by_source[source]["status"], "governed_composite")
            self.assertEqual(self.by_source[source]["targetBatch"], batch)

    def test_form_relation_workflow_sources_have_machine_proven_completion(self) -> None:
        batch = "p0-form-relation-workflow-completion-v1"
        sources = INVENTORY.BATCH_BINDINGS[batch]
        self.assertEqual(len(sources), 29)
        for source in sources:
            self.assertEqual(self.by_source[source]["status"], "governed_composite")
            self.assertEqual(self.by_source[source]["targetBatch"], batch)

    def test_shared_utility_scene_sources_have_machine_proven_completion(self) -> None:
        batch = "p0-shared-utility-scene-completion-v1"
        sources = INVENTORY.BATCH_BINDINGS[batch]
        self.assertEqual(len(sources), 20)
        for source in sources:
            self.assertEqual(self.by_source[source]["status"], "governed_composite")
            self.assertEqual(self.by_source[source]["targetBatch"], batch)

    def test_dataset_editor_analysis_sources_have_machine_proven_completion(self) -> None:
        batch = "p0-dataset-editor-analysis-ownership-v1"
        sources = INVENTORY.BATCH_BINDINGS[batch]
        self.assertEqual(len(sources), 8)
        for source in sources:
            self.assertIn(source, self.by_source)
            self.assertEqual(self.by_source[source]["status"], "governed_composite")
            self.assertEqual(self.by_source[source]["targetBatch"], batch)

    def test_residual_shared_scene_form_sources_have_machine_proven_completion(self) -> None:
        batch = "p0-residual-shared-scene-form-state-completion-v1"
        sources = INVENTORY.BATCH_BINDINGS[batch]
        self.assertIn("frontend/apps/web/src/pages/contractForm/DocumentLayoutDialog.vue", sources)
        self.assertCountEqual(sources, INVENTORY.OWNERSHIP["owners"][batch]["sources"])
        for source in sources:
            self.assertIn(source, self.by_source)
            self.assertEqual(self.by_source[source]["status"], "governed_composite")
            self.assertEqual(self.by_source[source]["targetBatch"], batch)

    def test_official_workspace_and_action_bindings_fail_closed(self):
        cases = [
            ('App.vue', '@click="session.loadPublicPageContracts(true)"', '@click="noop"'),
            ('components/product-list/ProductListSurface.vue', 'appearance="table"', 'appearance="section"'),
            ('components/role-home/WorkspaceHome.vue', '../product-page-patterns/ProductWorkspaceSurface.vue', '../Fake.vue'),
            ('components/role-home/WorkspaceHome.vue', ':aria-busy="loading || undefined"', ':aria-busy="false"'),
            ('components/business/MyWorkApprovalWorkspace.vue', ':aria-busy="busy || undefined"', ':aria-busy="false"'),
            ('pages/contractForm/ContractFormActionBlocks.vue', ':disabled="busy || !action.enabled"', ':disabled="false"'),
            ('pages/ContractPageRoute.vue', ':on-retry="reload"', ':on-retry="noop"'),
            ('pages/ContractPageRoute.vue', ':contract-defect="routeError.contractDefect"', ':contract-defect="undefined"'),
            ('components/template/NativeNodeComponent.vue', ':state="presentation.insight.tone"', 'state="info"'),
            ('components/template/NativeNodeComponent.vue', "'warning'", "'info'"),
            ('pages/contractForm/DocumentLayoutDialog.vue', 'sandbox=""', 'sandbox="allow-scripts"'),
            ('pages/contractForm/DocumentLayoutDialog.vue', '@click="sample"', '@click="save"'),
            ('pages/AnalysisPage.vue', ':label="error || labels.chartUnavailable"', ':label="null"'),
            ('pages/AnalysisPivotControls.vue', '@submit.prevent="apply"', '@submit.prevent="noop"'),
            ('components/product-shell/EnterpriseSidebarCatalog.vue', ':menu-search-nodes="menuSearchNodes"', ':menusearchnodes="menuSearchNodes"'),
            ('components/product-shell/EnterpriseSidebarCatalog.vue', ':has-navigation="navigation.length > 0"', ':hasnavigation="navigation.length > 0"'),
            ('components/scene/EnterpriseReadinessPanel.vue', 'variant="primary" @click="loadCatalog"', 'variant="primary" @click="noop"'),
        ]
        for suffix, before, after in cases:
            source = 'frontend/apps/web/src/' + suffix
            text = (ROOT / source).read_text(encoding='utf-8')
            with self.subTest(source=source, binding=before):
                self.assertIn(before, text)
                self.assertEqual(INVENTORY.classify(source, text.replace(before, after))[0], 'gap')

    def test_analysis_pivot_controls_are_mounted_and_dispatch_both_events(self) -> None:
        source = "frontend/apps/web/src/pages/AnalysisPage.vue"
        text = (ROOT / source).read_text(encoding="utf-8")
        without_controls, removed = re.subn(r"""<AnalysisPivotControls\b(?:[^>"']|"[^"]*"|'[^']*')*/>""", "", text)
        self.assertEqual(removed, 1)
        self.assertEqual(INVENTORY.classify(source, without_controls)[0], "gap")
        for event, handler in (
            ("apply", "emit('pivotEdit', $event)"),
            ("reset", "emit('pivotReset')"),
        ):
            binding = f' @{event}="{handler}"'
            with self.subTest(event=event):
                self.assertIn(binding, text)
                self.assertEqual(INVENTORY.classify(source, text.replace(binding, ""))[0], "gap")

    def test_retry_buttons_require_the_error_state_actions_slot(self) -> None:
        for source in (
            "frontend/apps/web/src/components/scene/EnterpriseReadinessPanel.vue",
        ):
            text = (ROOT / source).read_text(encoding="utf-8")
            for slot in ("<template>", "<template #unused>", '<template #actions v-if="false">'):
                with self.subTest(source=source, slot=slot):
                    self.assertIn("<template #actions>", text)
                    mutated = text.replace("<template #actions>", slot, 1)
                    status, reason = INVENTORY.classify(source, mutated)
                    self.assertEqual(status, "gap")
                    self.assertIn("missing bound action in ScInlineState actions slot", reason)

    def test_zero_gap_report_has_no_stale_next_batch(self) -> None:
        gap_sources = {
            item["source"] for item in self.report["surfaces"] if item["status"] == "gap"
        }
        self.assertEqual(self.report["summary"]["unassignedGapSourceCount"], 0)
        self.assertEqual(self.report["unassignedGapSources"], [])
        self.assertTrue(all(
            item["targetBatch"]
            for item in self.report["surfaces"]
            if item["status"] == "gap"
        ))
        if gap_sources:
            self.assertIsNotNone(self.report["nextBatch"])
            self.assertEqual(set(self.report["nextBatch"]["gapSources"]), gap_sources)
        else:
            self.assertIsNone(self.report["nextBatch"])

    def test_form_host_and_optional_collection_bindings_fail_closed(self) -> None:
        cases = (
            ("pages/contractForm/ContractFormDriverHost.vue", 'v-if="error || !renderModel"', 'v-if="false"'),
            ("pages/contractForm/ContractFormDriverHost.vue", 'state="empty"', 'state="info"'),
            ("components/professional-fields/ProfessionalDetailCollectionControl.vue", 'v-if="optionalPresentation?.render"', 'v-if="true"'),
            ("components/professional-fields/ProfessionalDetailCollectionControl.vue", ':adapter="guardedAdapter"', ':adapter="adapter"'),
            ("components/professional-fields/ProfessionalDetailCollectionControl.vue", ':label="optionalPresentation.linkedAmountMessage"', ':label="null"'),
        )
        for suffix, before, after in cases:
            with self.subTest(source=suffix, binding=before):
                source = "frontend/apps/web/src/" + suffix
                text = (ROOT / source).read_text(encoding="utf-8")
                self.assertIn(before, text)
                self.assertEqual(INVENTORY.classify(source, text.replace(before, after))[0], "gap")

    def test_collection_ownership_without_semantic_binding_fails_closed(self) -> None:
        source = "frontend/apps/web/src/components/product-list/CollectionPaginationFooter.vue"
        fake = """<template><nav :data-state=\"loading ? 'loading' : 'ready'\"></nav></template>
<script setup lang=\"ts\"></script>"""
        status, reason = INVENTORY.classify(source, fake)
        self.assertEqual(status, "gap")
        self.assertIn("data-semantic-component", reason)

    def test_state_binding_recognizes_success_band(self) -> None:
        text = """<template><ScInlineState :state="ok ? 'success' : 'error'" label="status" /></template>
<script setup>import ScInlineState from './design-system/ScInlineState.vue';</script>"""
        failures = INVENTORY.component_binding_failures(
            text,
            {"scinlinestate": {"states": {"success", "error"}}},
        )
        self.assertEqual(failures, [])

    def test_next_batch_missing_marker_fails_closed(self) -> None:
        source = "frontend/apps/web/src/components/page/BlockRenderer.vue"
        status, reason = INVENTORY.classify(source, "<ScErrorState />")
        self.assertEqual(status, "gap")
        self.assertIn("invalid bindings", reason)

    def test_comment_and_unused_import_cannot_fake_completion(self) -> None:
        source = "frontend/apps/web/src/components/page/BlockRenderer.vue"
        fake = """<template><!-- <ScErrorState density=\"compact\" :heading-level=\"5\" /> --></template>
<script setup>import ScErrorState from '../design-system/ScErrorState.vue';</script>"""
        status, _ = INVENTORY.classify(source, fake)
        self.assertEqual(status, "gap")

    def test_statically_dead_template_binding_cannot_fake_completion(self) -> None:
        source = "frontend/apps/web/src/components/page/BlockRenderer.vue"
        fake = """<template><section v-if=\"false\">
<ScErrorState density=\"compact\" :heading-level=\"5\" />
</section></template>
<script setup>import ScErrorState from '../design-system/ScErrorState.vue';</script>"""
        status, reason = INVENTORY.classify(source, fake)
        self.assertEqual(status, "gap")
        self.assertIn("template nodes 0", reason)

    def test_native_composites_require_explicit_reason(self) -> None:
        for source, reason in INVENTORY.DELIBERATE_NATIVE_COMPOSITES.items():
            self.assertEqual(self.by_source[source]["status"], "deliberate_native_composite")
            self.assertEqual(self.by_source[source]["reason"], reason)
            self.assertTrue(reason.strip())

    def test_formal_surface_cannot_regress_to_raw_control(self) -> None:
        source = "frontend/apps/web/src/components/template/NativeSmartAction.vue"
        fake = """<template><button>办理</button><ScButton>办理</ScButton></template>
<script setup>import ScButton from '../design-system/ScButton.vue';</script>"""
        status, reason = INVENTORY.classify(source, fake)
        self.assertEqual(status, "gap")
        self.assertIn("bypasses governed adapters", reason)

    def test_p0_p1_raw_control_bypass_is_zero(self) -> None:
        self.assertEqual(self.report["summary"]["p0P1RawControlBypassSurfaceCount"], 0)
        self.assertEqual(self.report["summary"]["p0P1RawControlBypassControlCount"], 0)
        self.assertEqual(self.report["completionPolicy"]["formalP0P1RawControlBypassTarget"], 0)

    def test_p3_surfaces_do_not_masquerade_as_p0_completion(self) -> None:
        for source in INVENTORY.P3_FILES:
            if source in self.by_source:
                self.assertEqual(self.by_source[source]["status"], "p3_out_of_scope")
                self.assertEqual(self.by_source[source]["formalProductLayer"], "P3")
        low_code = "frontend/apps/web/src/pages/contractForm/LowCodeFieldCreateDialog.vue"
        self.assertEqual(self.by_source[low_code]["status"], "p3_out_of_scope")

    def test_p3_surface_cannot_bypass_the_repo_wide_native_control_boundary(self) -> None:
        source = "frontend/apps/web/src/views/MenuConfigView.vue"
        self.assertTrue(INVENTORY.is_p3(source))
        status, reason = INVENTORY.classify(source, '<template><button type="button">保存</button></template>')
        self.assertEqual(status, "gap")
        self.assertIn("formal P3 surface bypasses governed adapters", reason)

    def test_p3_layer_label_survives_a_native_control_violation(self) -> None:
        source = "frontend/apps/web/src/views/SceneHealthView.vue"
        status, _ = INVENTORY.classify(source, "<template><select></select></template>")
        self.assertEqual(status, "gap")
        self.assertEqual(INVENTORY.layer_of(source), "P3")
        self.assertEqual(INVENTORY.layer_of("frontend/apps/web/src/pages/Foo.vue"), "P0/P1")

    def test_p3_state_primitive_ownership_deferral_stays_declared(self) -> None:
        source = "frontend/apps/web/src/views/MenuConfigView.vue"
        status, reason = INVENTORY.classify(source, "<template><div>loading 加载中</div></template>")
        self.assertEqual(status, "p3_out_of_scope")
        self.assertEqual(reason, INVENTORY.P3_OWNERSHIP_DEFERRAL_REASON)

    def test_p3_ownership_deferral_is_declared_and_counted(self) -> None:
        deferred = self.report["p3OwnershipDeferred"]
        self.assertTrue(deferred["deferred"])
        self.assertTrue(deferred["register"].strip())
        self.assertTrue(deferred["reason"].strip())
        expected = sorted(
            item["source"] for item in self.report["surfaces"] if item["status"] == "p3_out_of_scope"
        )
        self.assertEqual(deferred["surfaces"], expected)
        self.assertEqual(deferred["surfaceCount"], len(expected))
        self.assertGreater(len(expected), 0)

    def test_native_control_policy_scope_is_declared_and_covers_every_layer(self) -> None:
        policy = self.report["completionPolicy"]
        self.assertIn("P0-P4", policy["nativeControlScope"])
        self.assertIn("design-system adapter layer", policy["nativeControlScope"])
        self.assertTrue(policy["nativeControlRequiresExplicitCompositeOwnership"])
        self.assertTrue(policy["p3DoesNotBlockP0P1Completion"])

    def test_external_template_joins_the_evaluated_source(self) -> None:
        source = "frontend/apps/web/src/views/MenuConfigView.vue"
        vue_text = (ROOT / source).read_text(encoding="utf-8")
        text, externals = INVENTORY.resolve_source_text(ROOT / source)
        self.assertEqual(
            [path.relative_to(ROOT).as_posix() for path in externals],
            ["frontend/apps/web/src/views/menuConfig/template.html"],
        )
        # The rendered state primitive exists only in the external template.
        self.assertNotIn("<ScInlineState", vue_text)
        self.assertIn("<ScInlineState", text)

    def test_missing_external_template_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            orphan = root / "Orphan.vue"
            orphan.write_text('<template src="./missing.html"></template>\n', encoding="utf-8")
            with self.assertRaises(ValueError):
                INVENTORY.resolve_source_text(orphan)

    def test_object_task_page_is_owned_and_machine_bound(self) -> None:
        source = "frontend/apps/web/src/pages/contractForm/ObjectTaskPage.vue"
        self.assertIn(source, self.by_source)
        item = self.by_source[source]
        self.assertEqual(item["status"], "governed_composite")
        self.assertEqual(item["targetBatch"], "p0-inline-full-state-completion-v1")
        self.assertEqual(item["governedStatePrimitives"], ["ScInlineState"])

    def test_object_task_page_binding_fails_closed_when_state_changes(self) -> None:
        source = "frontend/apps/web/src/pages/contractForm/ObjectTaskPage.vue"
        text = (ROOT / source).read_text(encoding="utf-8")
        mutated = text.replace('state="info"', 'state="empty"')
        self.assertNotEqual(text, mutated)
        self.assertEqual(INVENTORY.classify(source, mutated)[0], "gap")

    def test_governed_state_primitive_vocabulary_covers_the_inline_state_guard(self) -> None:
        from scripts.verify.frontend_inline_state_guard import FILES as INLINE_STATE_FILES

        governed = {path.stem for path in INLINE_STATE_FILES.values()}
        self.assertTrue(governed.issubset(set(INVENTORY.GOVERNED_STATE_PRIMITIVES)))
        self.assertIn("ScLoading", INVENTORY.GOVERNED_STATE_PRIMITIVES)

    def test_p3_state_band_ownership_claims_are_rendered(self) -> None:
        self.assertTrue(INVENTORY.P3_STATE_BAND_OWNERSHIP)
        self.assertEqual(INVENTORY.p3_state_band_ownership_failures(), [])
        deferred = self.report["p3OwnershipDeferred"]
        self.assertEqual(
            deferred["stateBandOwned"],
            [
                {"source": source, "stateBands": sorted(INVENTORY.P3_STATE_BAND_OWNERSHIP[source])}
                for source in sorted(INVENTORY.P3_STATE_BAND_OWNERSHIP)
            ],
        )
        self.assertEqual(deferred["stateBandOwnedCount"], len(INVENTORY.P3_STATE_BAND_OWNERSHIP))
        self.assertTrue(deferred["stateBandOwnershipRule"].strip())
        deferred_sources = set(deferred["surfaces"])
        for entry in deferred["stateBandOwned"]:
            self.assertIn(entry["source"], deferred_sources)

    def test_p3_state_band_ownership_fails_closed_when_a_claim_stops_rendering(self) -> None:
        source = "frontend/apps/web/src/views/businessConfigSurface/BusinessConfigVersionPanel.vue"
        original = INVENTORY.resolve_source_text

        def mutated(path: Path) -> tuple[str, list[Path]]:
            text, externals = original(path)
            if ROOT / source == path:
                text = text.replace("<ScEmptyState", "<div data-dropped-governed-primitive")
            return text, externals

        INVENTORY.resolve_source_text = mutated
        try:
            failures = INVENTORY.p3_state_band_ownership_failures()
        finally:
            INVENTORY.resolve_source_text = original
        self.assertTrue(
            any(source in failure and "ScEmptyState:empty" in failure for failure in failures),
            failures,
        )

    def test_p3_state_band_ownership_rejects_a_non_p3_declaration(self) -> None:
        source = "frontend/apps/web/src/views/SceneHealthView.vue"
        self.assertTrue(INVENTORY.is_p3(source))
        INVENTORY.P3_STATE_BAND_OWNERSHIP[source] = ("ScEmptyState:empty",)
        try:
            failures = INVENTORY.p3_state_band_ownership_failures()
        finally:
            del INVENTORY.P3_STATE_BAND_OWNERSHIP[source]
        self.assertTrue(any(source in failure for failure in failures), failures)

    def test_p3_designer_and_tree_bands_are_owned_by_governed_primitives(self) -> None:
        """The designer and the dedicated tree render their empty bands through
        the governed primitive instead of a hand-written class, and the record
        names those exact surfaces."""
        retired = {
            "frontend/apps/web/src/pages/contractForm/CurrentFormFieldSettingsPanel.vue": (
                'class="contract-form-field-search-empty"',
                '<div v-else class="contract-field-selection-empty">',
                'class="contract-form-operation-log-empty"',
            ),
            "frontend/apps/web/src/views/MenuConfigView.vue": ("menu-selected-panel--empty",),
            "frontend/apps/web/src/views/businessConfigSurface/BusinessConfigApprovalPanel.vue": (
                'class="approval-step-empty">',
            ),
        }
        for source, gone in retired.items():
            self.assertTrue(INVENTORY.is_p3(source), source)
            self.assertIn(source, INVENTORY.P3_STATE_BAND_OWNERSHIP)
            text, _ = INVENTORY.resolve_source_text(ROOT / source)
            self.assertIn("ScEmptyState:empty", INVENTORY.rendered_state_bands(text), source)
            for fragment in gone:
                self.assertNotIn(fragment, text, f"{source} still renders {fragment}")
        self.assertEqual(
            INVENTORY.P3_STATE_BAND_OWNERSHIP["frontend/apps/web/src/views/BusinessConfigSurfaceView.vue"],
            ("ScErrorState:error", "ScInlineState:error", "ScInlineState:loading", "ScInlineState:success"),
        )

    def test_p3_state_band_ownership_fails_closed_on_a_dropped_designer_band(self) -> None:
        source = "frontend/apps/web/src/pages/contractForm/CurrentFormFieldSettingsPanel.vue"
        original = INVENTORY.resolve_source_text

        def mutated(path: Path) -> tuple[str, list[Path]]:
            text, externals = original(path)
            if ROOT / source == path:
                text = text.replace("<ScEmptyState", "<p data-dropped-governed-primitive")
            return text, externals

        INVENTORY.resolve_source_text = mutated
        try:
            failures = INVENTORY.p3_state_band_ownership_failures()
        finally:
            INVENTORY.resolve_source_text = original
        self.assertTrue(
            any(source in failure and "ScEmptyState:empty" in failure for failure in failures),
            failures,
        )

    def test_p3_state_band_ownership_fails_closed_on_a_changed_inline_state(self) -> None:
        source = "frontend/apps/web/src/views/BusinessConfigSurfaceView.vue"
        original = INVENTORY.resolve_source_text

        def mutated(path: Path) -> tuple[str, list[Path]]:
            text, externals = original(path)
            if ROOT / source == path:
                text = text.replace('state="success"', 'state="info"')
            return text, externals

        INVENTORY.resolve_source_text = mutated
        try:
            failures = INVENTORY.p3_state_band_ownership_failures()
        finally:
            INVENTORY.resolve_source_text = original
        self.assertTrue(
            any(source in failure and "ScInlineState:success" in failure for failure in failures),
            failures,
        )

    def test_external_template_sources_are_counted(self) -> None:
        self.assertEqual(self.report["p3OwnershipDeferred"]["externalTemplateCount"], 2)

    def test_report_binds_generator_and_all_vue_inputs(self) -> None:
        self.assertNotIn("sourceCommit", self.report)
        self.assertRegex(self.report["sourceIdentity"], r"^[0-9a-f]{64}$")
        self.assertRegex(self.report["generatorDigest"], r"^[0-9a-f]{64}$")
        self.assertRegex(self.report["inputDigest"], r"^[0-9a-f]{64}$")
        self.assertRegex(self.report["ownershipDigest"], r"^[0-9a-f]{64}$")
        expected_identity = hashlib.sha256(
            (
                f"{self.report['generatorDigest']}:"
                f"{self.report['ownershipDigest']}:"
                f"{self.report['inputDigest']}"
            ).encode("utf-8")
        ).hexdigest()
        self.assertEqual(self.report["sourceIdentity"], expected_identity)
        self.assertGreater(self.report["summary"]["surfaceCount"], 0)
        self.assertEqual(self.report["completionPolicy"]["formalP0P1UntreatedGapTarget"], 0)

    def test_formal_owner_source_cannot_be_removed_while_binding_remains(self) -> None:
        ownership = copy.deepcopy(INVENTORY.OWNERSHIP)
        batch = "p0-collection-state-control-completion-v1"
        removed = ownership["owners"][batch]["sources"].pop()
        failures = INVENTORY.ownership_binding_failures(ownership, INVENTORY.BATCH_BINDINGS)
        self.assertTrue(any("binding source lacks formal ownership" in failure and removed in failure for failure in failures))

    def test_formal_owner_batch_cannot_exist_without_bindings(self) -> None:
        ownership = copy.deepcopy(INVENTORY.OWNERSHIP)
        ownership["owners"]["p0-unbound-test"] = {
            "formalProductLayer": "P0",
            "sources": ["frontend/apps/web/src/components/Unbound.vue"],
        }
        failures = INVENTORY.ownership_binding_failures(ownership, INVENTORY.BATCH_BINDINGS)
        self.assertIn("formal P0/P1 owner lacks binding batch: p0-unbound-test", failures)

    def test_formal_source_cannot_have_multiple_owners(self) -> None:
        ownership = copy.deepcopy(INVENTORY.OWNERSHIP)
        duplicate = ownership["owners"]["p0-collection-state-control-completion-v1"]["sources"][0]
        ownership["owners"]["p0-navigation-hierarchy-composite-completion-v1"]["sources"].append(duplicate)
        failures = INVENTORY.ownership_binding_failures(ownership, INVENTORY.BATCH_BINDINGS)
        self.assertTrue(any("formal source has multiple owners" in failure and duplicate in failure for failure in failures))


if __name__ == "__main__":
    unittest.main()
