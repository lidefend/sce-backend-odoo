import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scripts.verify import frontend_decision_authority as authority

ROOT = Path(__file__).resolve().parents[2]

WORKBENCH = "frontend/apps/web/src/views/WorkbenchView.vue"
LIST_PAGE = "frontend/apps/web/src/pages/ListPage.vue"
NATIVE_ACTION = "frontend/apps/web/src/app/contract/nativeRecordAction.ts"
ANCHOR = "import { computed, h, onBeforeUnmount, onMounted, ref, useSlots, watch } from 'vue';"
MENU_CONFIG_VIEW = "frontend/apps/web/src/views/MenuConfigView.vue"
MENU_CONFIG_HANDLER = "addons/smart_core/handlers/menu_configuration.py"
PROJECTION_REFRESH = "frontend/apps/web/src/app/projectionRefreshRuntime.ts"


def _real_read_text(path: str) -> str:
    return (ROOT / path).read_text(encoding="utf-8")


def _injecting_read_text(rel_path: str, needle: str, replacement: str):
    def read_text(path: str) -> str:
        value = _real_read_text(path)
        if path == rel_path:
            assert needle in value, f"injection anchor missing in {rel_path}: {needle!r}"
            return value.replace(needle, replacement, 1)
        return value

    return read_text


class FrontendDecisionAuthorityGuardTests(unittest.TestCase):
    def _compare_ledger(self, inventory, read_text=None):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = Path(tmp) / "inventory.json"
            content = json.dumps(inventory)
            ledger.write_text(content, encoding="utf-8")
            with mock.patch.object(authority, "INVENTORY_PATH", ledger):
                result = authority.reconcile(read_text=read_text, compare_committed=True)
            self.assertEqual(content, ledger.read_text(encoding="utf-8"))
        return result

    def test_line_only_drift_is_advisory_and_reports_current_locations(self):
        inventory = authority.build_inventory()
        current = inventory["decisions"][0]["lines"][:]
        inventory["decisions"][0]["lines"] = [line + 10 for line in current]
        result = self._compare_ledger(inventory)
        self.assertEqual([], result["failures"])
        self.assertEqual(1, len(result["advisories"]))
        self.assertIn(f"current={current}", result["advisories"][0])

    def test_blank_line_shift_does_not_require_export(self):
        inventory = authority.build_inventory()
        def read_text(path):
            value = _real_read_text(path)
            return "\n\n" + value if path == WORKBENCH else value
        result = self._compare_ledger(inventory, read_text)
        self.assertEqual([], result["failures"])
        self.assertTrue(result["advisories"])

    def test_every_non_locator_row_field_remains_strict(self):
        original = authority.build_inventory()
        for field in original["decisions"][0]:
            if field == "lines":
                continue
            with self.subTest(field=field):
                inventory = json.loads(json.dumps(original))
                inventory["decisions"][0][field] = "semantic-drift"
                inventory["decisions"][0]["lines"] = [123]
                result = self._compare_ledger(inventory)
                self.assertTrue(any("out of sync" in x for x in result["failures"]))

    def test_missing_and_invalid_line_locators_are_rejected(self):
        original = authority.build_inventory()
        for lines in (None, [], [0], [-1], [True], ["12"], "12"):
            with self.subTest(lines=lines):
                inventory = json.loads(json.dumps(original))
                if lines is None:
                    del inventory["decisions"][0]["lines"]
                else:
                    inventory["decisions"][0]["lines"] = lines
                self.assertTrue(self._compare_ledger(inventory)["failures"])

    def test_summary_scope_and_row_membership_remain_strict(self):
        original = authority.build_inventory()
        for field in ("summary", "decisionScopes", "decisions"):
            with self.subTest(field=field):
                inventory = json.loads(json.dumps(original))
                inventory[field] = {} if field == "summary" else []
                self.assertTrue(self._compare_ledger(inventory)["failures"])

    def test_semantic_guard_runs_before_expensive_generated_checks(self):
        import subprocess
        result = subprocess.run(
            ["make", "--no-print-directory", "-n", "ci.generated_evidence.preflight"],
            cwd=ROOT, capture_output=True, text=True, check=True,
        )
        commands = result.stdout
        self.assertLess(commands.index("frontend_decision_authority_guard.py"),
                        commands.index("scripts/ci/generate_test_inventory.py"))
        self.assertNotIn("frontend_decision_authority.py --export", commands)

    def test_baseline_is_clean_and_non_trivial(self):
        """Negative-case precondition: the un-injected baseline must pass."""
        result = authority.reconcile()
        self.assertEqual([], result["failures"])
        summary = result["inventory"]["summary"]
        self.assertEqual(0, summary["unclassified"])
        self.assertGreater(summary["totalFindings"], 0)
        self.assertGreater(summary["contractDerived"], 0)
        self.assertEqual(0, summary["frontendLogicDefects"])

    def test_committed_ledger_matches_live_scan(self):
        result = authority.reconcile(compare_committed=True)
        self.assertEqual([], result["failures"])

    def test_new_business_state_decision_is_detected(self):
        read_text = _injecting_read_text(
            NATIVE_ACTION, "response.result.status === 'failure'", "response.result.status === 'brand_new_business_state'"
        )
        result = authority.reconcile(read_text=read_text)
        self.assertTrue(
            any("unregistered decision" in item for item in result["failures"]),
            result["failures"],
        )
        self.assertTrue(
            any("brand_new_business_state" in item for item in result["failures"]),
            result["failures"],
        )

    def test_new_capability_literal_gate_is_detected(self):
        read_text = _injecting_read_text(
            LIST_PAGE,
            "import { computed, h, onBeforeUnmount, onMounted, ref, useSlots, watch } from 'vue';",
            "if (hasCapability('brand.new.capability')) { /* x */ }\nconst canCreate =",
        )
        result = authority.reconcile(read_text=read_text)
        self.assertTrue(
            any("R1_capability_literal_gate" in item for item in result["failures"]),
            result["failures"],
        )

    def test_new_intent_literal_is_detected(self):
        read_text = _injecting_read_text(
            LIST_PAGE,
            ANCHOR,
            "// injected: intent: 'brand.new.intent'\nconst injectedIntent = { intent: 'brand.new.intent' };\nexport",
        )
        result = authority.reconcile(read_text=read_text)
        self.assertTrue(
            any("brand.new.intent" in item for item in result["failures"]),
            result["failures"],
        )

    def test_new_action_id_literal_is_detected(self):
        read_text = _injecting_read_text(
            LIST_PAGE,
            ANCHOR,
            "const injected = { action_id: 'brand_new_action_id' };\nexport",
        )
        result = authority.reconcile(read_text=read_text)
        self.assertTrue(
            any("R5_action_id_literal" in item for item in result["failures"]),
            result["failures"],
        )

    def test_declared_ui_state_literal_is_not_a_failure(self):
        """The declared render/interaction class must keep UI states green."""
        read_text = _injecting_read_text(
            NATIVE_ACTION,
            "response.result.status === 'failure'",
            "response.result.status === 'failure' || status === 'loading'",
        )
        result = authority.reconcile(read_text=read_text)
        self.assertEqual([], result["failures"])

    def test_contract_derived_intent_must_be_declared_in_catalog(self):
        catalog = json.loads((ROOT / "docs/contract/exports/intent_catalog.json").read_text("utf-8"))
        catalog["intents"] = [item for item in catalog["intents"] if item.get("intent") != "chatter.post"]
        with tempfile.TemporaryDirectory() as tmp:
            tmp_catalog = Path(tmp) / "intent_catalog.json"
            tmp_catalog.write_text(json.dumps(catalog), encoding="utf-8")
            with mock.patch.object(authority, "INTENT_CATALOG_PATH", tmp_catalog):
                result = authority.reconcile()
        self.assertTrue(
            any("chatter.post" in item for item in result["failures"]),
            result["failures"],
        )

    def test_missing_evidence_file_is_detected(self):
        patched = dict(authority.AUTHORITY)
        patched["R4_business_state_literal|brand_new_business_state"] = {
            "classification": "contract-derived",
            "evidence": "addons/does/not/exist.py:1",
        }
        read_text = _injecting_read_text(
            NATIVE_ACTION, "response.result.status === 'failure'", "response.result.status === 'brand_new_business_state'"
        )
        with mock.patch.object(authority, "AUTHORITY", patched):
            result = authority.reconcile(read_text=read_text)
        self.assertTrue(
            any("missing evidence file" in item for item in result["failures"]),
            result["failures"],
        )

    def test_stale_committed_ledger_is_detected(self):
        with tempfile.TemporaryDirectory() as tmp:
            stale = Path(tmp) / "inventory.json"
            stale.write_text(json.dumps({"schemaVersion": 1}), encoding="utf-8")
            with mock.patch.object(authority, "INVENTORY_PATH", stale):
                result = authority.reconcile(compare_committed=True)
        self.assertTrue(
            any("out of sync" in item for item in result["failures"]),
            result["failures"],
        )

    def test_menu_handling_state_derivation_is_detected(self):
        """Deriving the handling state locally must fail the projection guard."""
        read_text = _injecting_read_text(
            MENU_CONFIG_VIEW,
            "  const projected = String(menu?.handling_state || '').trim();\n"
            "  return CONTRACT_MENU_HANDLING_STATES.has(projected) ? projected : 'unconfigured';",
            "  const draft = menu ? drafts[menu.id] : null;\n"
            "  return draft?.policy_id ? 'hidden' : 'unconfigured';",
        )
        result = authority.reconcile(read_text=read_text)
        self.assertTrue(
            any("derives the menu handling state" in item for item in result["failures"]),
            result["failures"],
        )

    def test_backend_menu_handling_state_projection_is_pinned(self):
        """Dropping the backend projection must fail the consumption guard."""
        base = _real_read_text

        def read_text(path: str) -> str:
            value = base(path)
            if path == MENU_CONFIG_HANDLER:
                return value.replace("handling_state", "menu_handling_projection")
            return value

        result = authority.reconcile(read_text=read_text)
        self.assertTrue(
            any("no longer projects the per-menu handling state" in item for item in result["failures"]),
            result["failures"],
        )

    def test_declared_client_trace_label_must_be_emitted(self):
        """A declared client trace label that is no longer emitted is stale."""
        read_text = _injecting_read_text(
            PROJECTION_REFRESH,
            "intent: 'local:projection_refresh'",
            "intent: 'local:some_other_label'",
        )
        result = authority.reconcile(read_text=read_text)
        self.assertTrue(
            any("is not emitted by" in item for item in result["failures"]),
            result["failures"],
        )

    def test_declared_client_trace_label_must_not_dispatch(self):
        """A client-only trace label dispatching a backend request is a defect."""
        read_text = _injecting_read_text(
            PROJECTION_REFRESH,
            "  if (targets.length && ctx.ownsOperation?.() !== false) ctx.recordTrace?.({",
            "  await intentRequest({ intent: 'local:projection_refresh' });\n"
            "  if (targets.length && ctx.ownsOperation?.() !== false) ctx.recordTrace?.({",
        )
        result = authority.reconcile(read_text=read_text)
        self.assertTrue(
            any("dispatches a backend request" in item for item in result["failures"]),
            result["failures"],
        )

    def test_missing_committed_ledger_is_detected(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "absent.json"
            with mock.patch.object(authority, "INVENTORY_PATH", missing):
                result = authority.reconcile(compare_committed=True)
        self.assertTrue(
            any("ledger is missing" in item for item in result["failures"]),
            result["failures"],
        )


if __name__ == "__main__":
    unittest.main()
