#!/usr/bin/env python3
"""Focused behaviour tests for the reuse-first business-entry matrix entry.

They lock the evidence-locality contract: the governed Make target forwards
``SC_ACCEPTANCE_OUTPUT_DIR`` even when the caller left it unset, so the entry
must treat an empty or blank value as "unset" and keep writing evidence into the
declared default directory instead of resolving to the repository root
(``Path('') == '.'``) and leaking ``summary.json`` into the worktree.

They also lock the immutability contract: the ledger records the ``summary.json``
each unit was folded from, so the default must be a per-run subdirectory of the
declared location. A fixed default would let a later, narrower run overwrite an
earlier run's evidence and break the ledger's source pointers, which is precisely
the failure a targeted reverification would otherwise cause.
"""
from __future__ import annotations

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scripts.verify import business_entry_matrix_incremental as incremental

REPO_ROOT = Path(incremental.__file__).resolve().parents[2]
SCOPE_ADAPTER = REPO_ROOT / "scripts" / "verify" / "business_entry_matrix_scope.mjs"

_CSV = (
    "menu_xmlid,action_xmlid,label,domain,model,scope_disposition,batch,role_authority,rendering_path,acceptance_status\n"
    'menu.a,action.a,A,core,res.partner,,b1,"{}",list,pending\n'
    'menu.b,action.b,B,core,res.partner,,b1,"{}",list,pending\n'
)


def _release_fixture(tmpdir: Path) -> dict[str, str]:
    policy = tmpdir / "release.json"
    policy.write_text(json.dumps({
        "products": [{
            "product_key": "construction.standard",
            "menu_groups": [{"group_label": "core", "menus": [
                {"menu_xmlid": "menu.a", "label": "A"},
                {"menu_xmlid": "menu.b", "label": "B"},
            ]}],
        }],
    }), encoding="utf-8")
    exposure = tmpdir / "exposure.json"
    exposure.write_text(json.dumps({"non_action_delivery_entries": {}}), encoding="utf-8")
    return {
        "SC_ENTRY_MATRIX_RELEASE_POLICY": str(policy),
        "SC_ENTRY_MATRIX_EXPOSURE_REGISTRY": str(exposure),
    }


class EmitResultsStatusTests(unittest.TestCase):
    """A surface verdict must never rewrite a sibling entry's own outcome.

    The probe aggregates ``summary.ok`` / ``summary.fatal`` for its process exit
    code. Folding that aggregate into every executed unit once stamped all 87
    passing siblings as ``checked=failed`` because two unrelated entries timed
    out, which poisoned the reuse ledger. Per-unit status must come only from
    ``summary.entries[]``; a selected key with no per-entry observation carries
    no proof and stays non-reusable.
    """

    def _run_raw(self, summary: dict) -> subprocess.CompletedProcess:
        with tempfile.TemporaryDirectory() as tmp:
            tmpdir = Path(tmp)
            (tmpdir / "matrix.csv").write_text(_CSV, encoding="utf-8")
            (tmpdir / "overlay.json").write_text(
                json.dumps({"denied_role_candidates": [], "entries": {}, "defaults": {}}), encoding="utf-8"
            )
            (tmpdir / "closures.json").write_text(
                json.dumps({
                    "schema": "business_entry_negative_closures.v1",
                    "base_url": "http://fixture.invalid", "database": "sc_demo",
                    "served_revision": "deadbeefdeadbeefdeadbeefdeadbeefdeadbeef",
                    "acting": {"login": "wutao", "company_id": 1, "role_xmlids": ["base.group_user"], "published_targets": {}},
                    "candidates": {},
                }),
                encoding="utf-8",
            )
            bound = {**summary, "session_company_id": summary.get("session_company_id", 1)}
            (tmpdir / "summary.json").write_text(json.dumps(bound), encoding="utf-8")
            (tmpdir / "plan.json").write_text(json.dumps({"affected": ["menu.a", "menu.b"]}), encoding="utf-8")
            out = tmpdir / "results.json"
            env = dict(os.environ)
            env.update(
                {
                    "SC_ACCEPTANCE_FRONTEND_URL": "http://fixture.invalid",
                    "SC_ACCEPTANCE_DATABASE": "sc_demo",
                    "SC_ACCEPTANCE_TARGET_SHA": "deadbeefdeadbeefdeadbeefdeadbeefdeadbeef",
                    "SC_ENTRY_MATRIX_CSV": str(tmpdir / "matrix.csv"),
                    **_release_fixture(tmpdir),
                    "SC_ENTRY_MATRIX_OVERLAY": str(tmpdir / "overlay.json"),
                    "SC_ENTRY_MATRIX_CLOSURES": str(tmpdir / "closures.json"),
                    "ACCEPTANCE_LOGIN": "wutao",
                }
            )
            units_path = tmpdir / "units.json"
            subprocess.run(["node", str(SCOPE_ADAPTER), "--emit-units", str(units_path)],
                           cwd=REPO_ROOT, env=env, check=True, capture_output=True)
            units = json.loads(units_path.read_text())
            binding = {"identity": units["identity"], "units": units["units"]}
            bound = {
                "schema": "business_entry_matrix_browser.v1",
                "base_url": "http://fixture.invalid", "database": "sc_demo", "login": "wutao",
                "acting": {"login": "wutao", "company_id": 1, "role_xmlids": ["base.group_user"]},
                "observation_binding": binding, **bound,
            }
            (tmpdir / "summary.json").write_text(json.dumps(bound), encoding="utf-8")
            (tmpdir / "plan.json").write_text(json.dumps({
                "affected": ["menu.a", "menu.b"], "observation_binding": binding,
            }), encoding="utf-8")
            result = subprocess.run(
                [
                    "node",
                    str(SCOPE_ADAPTER),
                    "--emit-results",
                    str(out),
                    "--summary",
                    str(tmpdir / "summary.json"),
                    "--plan",
                    str(tmpdir / "plan.json"),
                ],
                cwd=REPO_ROOT,
                env=env,
                check=False,
                text=True,
                capture_output=True,
            )
            result.results_text = out.read_text(encoding="utf-8") if out.exists() else ""  # type: ignore[attr-defined]
            return result

    def _run(self, summary: dict) -> dict:
        result = self._run_raw(summary)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.results_text)  # type: ignore[attr-defined]

    def test_one_failing_entry_does_not_rewrite_its_siblings(self) -> None:
        document = self._run(
            {
                "ok": False,
                "selection": {"keys": ["menu.a", "menu.b"]},
                "entries": [{"entry": "menu.a", "status": "exception"}, {"entry": "menu.b"}],
            }
        )
        self.assertEqual(document["results"], {"menu.a": "exception", "menu.b": "checked"})
        self.assertFalse(document["surface_ok"])
        self.assertFalse(document["surface_fatal"])

    def test_no_unit_is_ever_recorded_with_a_surface_derived_suffix(self) -> None:
        document = self._run(
            {
                "ok": False,
                "selection": {"keys": ["menu.a", "menu.b"]},
                "entries": [{"entry": "menu.a", "status": "exception"}, {"entry": "menu.b"}],
            }
        )
        offenders = {key: value for key, value in document["results"].items() if "=failed" in value}
        self.assertEqual(offenders, {})

    def test_fatal_probe_without_observations_keeps_every_unit_unproven(self) -> None:
        document = self._run({"ok": False, "fatal": True, "selection": {"keys": ["menu.a", "menu.b"]}})
        self.assertEqual(document["results"], {"menu.a": "failed", "menu.b": "failed"})
        self.assertTrue(document["surface_fatal"])
        self.assertEqual(sorted(unit["id"] for unit in document["executed_units"]), ["menu.a", "menu.b"])

    def test_a_partial_run_keeps_unreached_units_unrecorded(self) -> None:
        """An interrupted probe proves only what it concluded.

        The run reached ``menu.a`` and declared ``completeness:partial``;
        ``menu.b`` was never executed. Recording ``menu.b`` as a failure would
        make the next incremental pass refuse to resume it as an unchanged
        failure, so the unreached unit must stay unrecorded — neither passed nor
        failed — and the declared plan must be narrowed to what was reached.
        """
        document = self._run(
            {
                "ok": False,
                "completeness": "partial",
                "selection": {"keys": ["menu.a", "menu.b"]},
                "entries": [{"entry": "menu.a", "status": "checked"}],
            }
        )
        self.assertTrue(document["partial"])
        self.assertEqual(document["results"], {"menu.a": "checked"})
        self.assertEqual([unit["id"] for unit in document["executed_units"]], ["menu.a"])
        self.assertEqual(document["planned_affected"], ["menu.a"])

    def test_a_partial_run_with_no_conclusion_records_nothing(self) -> None:
        """An interrupted run that reached no entry folds no unit at all."""
        document = self._run(
            {
                "ok": False,
                "completeness": "partial",
                "selection": {"keys": ["menu.a", "menu.b"]},
            }
        )
        self.assertTrue(document["partial"])
        self.assertEqual(document["results"], {})
        self.assertEqual(document["executed_units"], [])
        self.assertEqual(document["planned_affected"], [])

    def test_successful_surface_records_every_entry_as_checked(self) -> None:
        document = self._run(
            {
                "ok": True,
                "selection": {"keys": ["menu.a", "menu.b"]},
                "entries": [{"entry": "menu.a"}, {"entry": "menu.b"}],
            }
        )
        self.assertEqual(document["results"], {"menu.a": "checked", "menu.b": "checked"})
        self.assertTrue(document["surface_ok"])

    def test_an_observation_from_another_company_is_refused(self) -> None:
        """The recorded status must belong to the company reuse is bound to."""
        result = self._run_raw(
            {
                "ok": True,
                "session_company_id": 2,
                "selection": {"keys": ["menu.a"]},
                "entries": [{"entry": "menu.a"}],
            }
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("company 2", result.stderr + result.stdout)

    def test_an_observation_without_a_company_readback_is_refused(self) -> None:
        result = self._run_raw(
            {
                "ok": True,
                "session_company_id": None,
                "selection": {"keys": ["menu.a"]},
                "entries": [{"entry": "menu.a"}],
            }
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("no acting-company readback", result.stderr + result.stdout)


class PartialFoldPlanTests(unittest.TestCase):
    """Lock the fold decision for an interrupted observation.

    ``partial_fold_plan`` is the single place that decides what a probe
    observation may be folded into. It must never turn an unreached unit into a
    recorded failure, and it must never fold an observation that concluded
    nothing.
    """

    def test_a_partial_observation_folds_only_its_conclusions(self) -> None:
        plan = incremental.partial_fold_plan(
            {"partial": True, "executed_units": [{"id": "menu.a"}]}, selected_count=3
        )
        self.assertTrue(plan["partial"])
        self.assertTrue(plan["record"])
        self.assertEqual(plan["folded"], 1)
        self.assertEqual(plan["unreached"], 2)

    def test_a_partial_observation_without_conclusions_folds_nothing(self) -> None:
        plan = incremental.partial_fold_plan({"partial": True, "executed_units": []}, selected_count=3)
        self.assertFalse(plan["record"])
        self.assertEqual(plan["folded"], 0)
        self.assertEqual(plan["unreached"], 3)

    def test_a_complete_observation_reports_no_unreached_units(self) -> None:
        plan = incremental.partial_fold_plan(
            {"executed_units": [{"id": "menu.a"}, {"id": "menu.b"}]}, selected_count=2
        )
        self.assertFalse(plan["partial"])
        self.assertTrue(plan["record"])
        self.assertEqual(plan["unreached"], 0)


class ParallelProbeTests(unittest.TestCase):
    def test_concurrency_is_bounded_and_partitioning_is_deterministic(self) -> None:
        self.assertEqual(
            incremental.partition_probe_keys(["menu.a", "menu.b", "menu.c", "menu.d", "menu.e"], 4),
            [["menu.a", "menu.e"], ["menu.b"], ["menu.c"], ["menu.d"]],
        )
        self.assertEqual(incremental.resolve_probe_concurrency(99, unit_count=3), 3)
        self.assertEqual(incremental.resolve_probe_concurrency("invalid", unit_count=3), 1)

    def test_child_summaries_merge_in_declared_order(self) -> None:
        first = {
            "schema": "business_entry_matrix_browser.v1",
            "selection": {"keys": ["menu.a"], "entries": ["menu.a"]},
            "assertion_summary": {"entry_navigation": {"passed": 1}},
            "observations": [{"entry": "menu.a", "stage": "paging"}],
            "console_errors": [],
            "problems": [],
            "entries": [{"entry": "menu.a", "status": "checked"}],
            "completeness": "complete",
            "ok": True,
        }
        second = {
            "schema": "business_entry_matrix_browser.v1",
            "selection": {"keys": ["menu.b"], "entries": ["menu.b"]},
            "assertion_summary": {"entry_navigation": {"passed": 1}},
            "observations": [{"entry": "menu.b", "stage": "paging"}],
            "console_errors": ["console.error: fixture"],
            "problems": [],
            "entries": [{"entry": "menu.b", "status": "checked"}],
            "completeness": "complete",
            "ok": True,
        }
        merged = incremental.merge_probe_summaries([second, first], ["menu.a", "menu.b"])
        self.assertEqual([entry["entry"] for entry in merged["entries"]], ["menu.a", "menu.b"])
        self.assertEqual(merged["selection"]["keys"], ["menu.a", "menu.b"])
        self.assertEqual(merged["assertion_summary"]["entry_navigation"]["passed"], 2)
        self.assertEqual(merged["completeness"], "complete")
        self.assertTrue(merged["ok"])

    def test_a_partial_or_failed_child_keeps_the_merged_observation_open(self) -> None:
        child = {
            "schema": "business_entry_matrix_browser.v1",
            "selection": {"keys": ["menu.a", "menu.b"], "entries": ["menu.a", "menu.b"]},
            "assertion_summary": {},
            "observations": [],
            "console_errors": [],
            "problems": [],
            "entries": [{"entry": "menu.a", "status": "checked"}],
            "completeness": "partial",
            "ok": False,
        }
        merged = incremental.merge_probe_summaries(
            [child],
            ["menu.a", "menu.b"],
            child_problems=["browser shard 2 exited 1 without summary.json"],
        )
        self.assertEqual([entry["entry"] for entry in merged["entries"]], ["menu.a"])
        self.assertEqual(merged["completeness"], "partial")
        self.assertFalse(merged["ok"])
        self.assertTrue(merged["problems"])


class RequestedOnlySelectionTests(unittest.TestCase):
    def test_requested_only_narrows_an_all_uncovered_plan(self):
        selection = incremental.restrict_selection_to_requested(
            {"affected": ["menu.a", "menu.b", "menu.c"], "execute": ["menu.a", "menu.b", "menu.c"]},
            ["menu.b", "menu.c"],
        )
        self.assertTrue(selection["requested_only"])
        self.assertEqual(selection["execute"], ["menu.b", "menu.c"])
        self.assertEqual(selection["affected"], ["menu.b", "menu.c"])
        self.assertEqual(selection["unrequested_affected"], ["menu.a"])

    def test_requested_only_does_not_turn_a_reused_unit_into_execution(self):
        selection = incremental.restrict_selection_to_requested(
            {"affected": ["menu.b"], "execute": ["menu.b"], "reused": ["menu.a"]},
            ["menu.a", "menu.b"],
        )
        self.assertEqual(selection["execute"], ["menu.b"])
        self.assertEqual(selection["unrequested_affected"], [])

    def test_requested_only_preserves_an_authorized_blocked_retry(self):
        selection = incremental.restrict_selection_to_requested(
            {"affected": [], "execute": ["menu.failed"], "reused": []},
            ["menu.failed"],
        )
        self.assertEqual(selection["execute"], ["menu.failed"])
        self.assertEqual(selection["affected"], [])
        self.assertEqual(selection["unrequested_affected"], [])


class FailedEntryReuseTests(unittest.TestCase):
    def test_a_blocking_form_failure_is_never_reused_as_checked(self) -> None:
        from scripts.ops.evidence_scope import (
            LEDGER_SCHEMA,
            UNITS_SCHEMA,
            plan_units,
            record_units,
            select_units,
        )

        document = {
            "schema": UNITS_SCHEMA,
            "check": "verify.frontend.business_entry.matrix.browser",
            "identity": {"database": "sc_demo", "served_revision": "review"},
            "units": [{"id": "menu.form", "fingerprint": "f" * 64, "required": True}],
        }
        results = {
            "schema": "evidence_scope.results.v1",
            "executed_units": [{"id": "menu.form", "fingerprint": "f" * 64}],
            "planned_affected": ["menu.form"],
            "results": {"menu.form": "collection_failed"},
        }
        empty = {"schema": LEDGER_SCHEMA, "check": document["check"], "identity": {}, "units": {}, "runs": []}
        ledger = record_units(document, empty, results)
        plan = plan_units(document, ledger)
        selection = select_units(document, plan, [])
        self.assertEqual(plan["reusable"], [])
        self.assertEqual(plan["blocked"], ["menu.form"])
        self.assertEqual(selection["execute"], [])


class EmitUnitsIdentityTests(unittest.TestCase):
    """The declared surface must bind the served bundle, not the deploying commit.

    Binding the deployed commit made every mainline merge re-open all declared
    entries, including merges that never rebuilt the frontend. The identity must
    therefore carry the served artifact fingerprint, keep the deployment
    revision as provenance only, and degrade visibly when the runtime publishes
    no fingerprint.
    """

    BUNDLE = "c" * 64

    def _emit_raw(self, tmpdir: Path, closures: dict, env_extra: dict) -> subprocess.CompletedProcess:
        (tmpdir / "matrix.csv").write_text(_CSV, encoding="utf-8")
        (tmpdir / "overlay.json").write_text(
            json.dumps({"denied_role_candidates": [], "entries": {}, "defaults": {}}), encoding="utf-8"
        )
        (tmpdir / "closures.json").write_text(json.dumps({
            "base_url": "http://fixture.invalid", "database": "sc_demo",
            "served_revision": env_extra.get("SC_ACCEPTANCE_TARGET_SHA", "deadbeefdeadbeefdeadbeefdeadbeefdeadbeef"),
            **closures,
        }), encoding="utf-8")
        out = tmpdir / "units.json"
        env = dict(os.environ)
        env.update(
            {
                "SC_ACCEPTANCE_FRONTEND_URL": "http://fixture.invalid",
                "SC_ACCEPTANCE_DATABASE": "sc_demo",
                "SC_ACCEPTANCE_TARGET_SHA": "deadbeefdeadbeefdeadbeefdeadbeefdeadbeef",
                "SC_ENTRY_MATRIX_CSV": str(tmpdir / "matrix.csv"),
                **_release_fixture(tmpdir),
                "SC_ENTRY_MATRIX_OVERLAY": str(tmpdir / "overlay.json"),
                "SC_ENTRY_MATRIX_CLOSURES": str(tmpdir / "closures.json"),
                "ACCEPTANCE_LOGIN": "wutao",
            }
        )
        for key in ("SC_ACCEPTANCE_FRONTEND_BUILD_SHA",):
            env.pop(key, None)
        env.update(env_extra)
        result = subprocess.run(
            ["node", str(SCOPE_ADAPTER), "--emit-units", str(out)],
            cwd=REPO_ROOT, env=env, check=False, text=True, capture_output=True,
        )
        result.units_text = out.read_text(encoding="utf-8") if out.exists() else ""  # type: ignore[attr-defined]
        return result

    def _read_closures(self) -> dict:
        return {
            "schema": "business_entry_negative_closures.v1",
            "acting": {"login": "wutao", "company_id": 1, "role_xmlids": ["base.group_user"], "published_targets": {}},
            "candidates": {},
        }

    def test_historical_receipt_cannot_plan_current_authority(self):
        closures = self._read_closures()
        del closures["acting"]["published_targets"]
        with tempfile.TemporaryDirectory() as tmp:
            result = self._emit_raw(Path(tmp), closures, {})
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("live native authority observations are required", result.stderr)

    def _emit(self, tmpdir: Path, env_extra: dict) -> dict:
        result = self._emit_raw(tmpdir, self._read_closures(), env_extra)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.units_text)  # type: ignore[attr-defined]

    def test_the_deployment_is_provenance_and_the_surface_binds_per_unit(self) -> None:
        """The serving deploy is recorded, never a shared validity input.

        Binding the deploying commit into the identity re-walked every entry on
        every merge. It is provenance now; the served artifact binds each unit's
        ``surface_inputs`` instead of the shared environment identity.
        """
        with tempfile.TemporaryDirectory() as tmp:
            document = self._emit(Path(tmp), {"SC_ACCEPTANCE_FRONTEND_BUILD_SHA": self.BUNDLE})
        self.assertNotIn("frontend_build_sha256", document["identity"])
        self.assertNotIn("served_revision", document["identity"])
        self.assertEqual(document["provenance"]["frontend_build_sha256"], self.BUNDLE)
        self.assertEqual(document["provenance"]["served_revision"],
                         "deadbeefdeadbeefdeadbeefdeadbeefdeadbeef")
        self.assertEqual(document["provenance"]["reuse_identity_key"], "frontend_build_sha256")

    def test_a_runtime_without_a_fingerprint_still_plans_from_the_artifact_degradation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            document = self._emit(Path(tmp), {})
        self.assertNotIn("frontend_build_sha256", document["identity"])
        self.assertEqual(document["provenance"]["served_revision"],
                         "deadbeefdeadbeefdeadbeefdeadbeefdeadbeef")
        self.assertIsNone(document["provenance"]["frontend_build_sha256"])
        self.assertEqual(document["provenance"]["reuse_identity_key"], "served_revision")

    def test_a_malformed_declared_fingerprint_does_not_bind_the_artifact(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            document = self._emit(Path(tmp), {"SC_ACCEPTANCE_FRONTEND_BUILD_SHA": "not-a-fingerprint"})
        self.assertNotIn("frontend_build_sha256", document["identity"])
        self.assertIsNone(document["provenance"]["frontend_build_sha256"])
        self.assertEqual(document["provenance"]["reuse_identity_key"], "served_revision")

    def test_the_identity_binds_the_authoritative_acting_company(self) -> None:
        """The acting company is a readback, not a shared candidate list.

        Binding the declared candidate order into every entry made one
        candidate change re-open all declared entries, and the entry never bound
        the company the evidence was collected in at all. The company now comes
        from the authoritative acting-principal observation, and the candidate
        order is demoted to provenance.
        """
        with tempfile.TemporaryDirectory() as tmp:
            document = self._emit(Path(tmp), {"SC_ACCEPTANCE_FRONTEND_BUILD_SHA": self.BUNDLE})
        self.assertEqual(document["identity"]["acting_company_id"], 1)
        self.assertIn("acting_role_closure_sha256", document["identity"],
                      "the acting account's own role closure must bind reuse")
        self.assertNotIn("denied_role_candidates", document["identity"])
        self.assertEqual(document["provenance"]["acting_company_id"], 1)
        self.assertEqual(document["provenance"]["acting_login"], "wutao")

    def test_a_snapshot_without_the_acting_readback_refuses_to_plan(self) -> None:
        """Fail-closed: no authoritative company readback, no reuse decision."""
        with tempfile.TemporaryDirectory() as tmp:
            closures = {
                "schema": "business_entry_negative_closures.v1",
                "acting": {"login": "wutao"},
                "candidates": {},
            }
            result = self._emit_raw(Path(tmp), closures, {})
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("acting-company readback", result.stderr + result.stdout)

    def test_a_snapshot_without_the_acting_role_closure_refuses_to_plan(self) -> None:
        """Fail-closed: the acting account's own permissions must bind reuse.

        The same login in the same company with a changed role closure reaches a
        different record set, so a snapshot that never observed the closure
        cannot support a reuse decision.
        """
        with tempfile.TemporaryDirectory() as tmp:
            closures = {
                "schema": "business_entry_negative_closures.v1",
                "acting": {"login": "wutao", "company_id": 1},
                "candidates": {},
            }
            result = self._emit_raw(Path(tmp), closures, {})
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("acting-principal role closure", result.stderr + result.stdout)

    def test_a_snapshot_with_no_acting_block_refuses_to_plan(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            result = self._emit_raw(Path(tmp), {"schema": "business_entry_negative_closures.v1", "candidates": {}}, {})
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("observed login (none)", result.stderr + result.stdout)

    def test_a_snapshot_observing_another_login_refuses_to_plan(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            closures = {
                "schema": "business_entry_negative_closures.v1",
                "acting": {"login": "someone_else", "company_id": 1},
                "candidates": {},
            }
            result = self._emit_raw(Path(tmp), closures, {})
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("observed login someone_else", result.stderr + result.stdout)


class ReuseBundleResolutionTests(unittest.TestCase):
    """The resolved artifact fingerprint decides whether reuse is incremental."""

    def _response(self, payload) -> mock.MagicMock:
        response = mock.MagicMock()
        response.read.return_value = json.dumps(payload).encode("utf-8")
        response.__enter__ = lambda instance: instance
        response.__exit__ = lambda instance, *args: False
        return response

    def test_the_published_fingerprint_is_adopted(self) -> None:
        with mock.patch.object(incremental.urllib.request, "urlopen",
                               return_value=self._response({"frontend_build_sha256": "D" * 64})) as called:
            resolved = incremental.resolve_reuse_bundle_identity("http://runtime.invalid:18081/")
        self.assertEqual(resolved, "d" * 64)
        self.assertEqual(called.call_args.args[0], "http://runtime.invalid:18081/api/runtime-version")

    def test_a_runtime_without_a_fingerprint_degrades(self) -> None:
        with mock.patch.object(incremental.urllib.request, "urlopen",
                               return_value=self._response({"source_revision": "e" * 40})):
            self.assertEqual(incremental.resolve_reuse_bundle_identity("http://runtime.invalid:18081"), "")

    def test_a_malformed_fingerprint_is_not_adopted(self) -> None:
        with mock.patch.object(incremental.urllib.request, "urlopen",
                               return_value=self._response({"frontend_build_sha256": "unknown"})):
            self.assertEqual(incremental.resolve_reuse_bundle_identity("http://runtime.invalid:18081"), "")

    def test_an_unreachable_runtime_degrades_instead_of_failing(self) -> None:
        with mock.patch.object(incremental.urllib.request, "urlopen",
                               side_effect=incremental.urllib.error.URLError("refused")):
            self.assertEqual(incremental.resolve_reuse_bundle_identity("http://runtime.invalid:18081"), "")

    def test_a_blank_base_url_degrades_without_calling_the_runtime(self) -> None:
        with mock.patch.object(incremental.urllib.request, "urlopen") as called:
            self.assertEqual(incremental.resolve_reuse_bundle_identity("   "), "")
        called.assert_not_called()


class OutputDirResolutionTests(unittest.TestCase):
    def test_missing_env_falls_back_under_the_default_directory(self) -> None:
        resolved = incremental.resolve_output_dir({}, stamp='20260101T000000Z', selection='a,b')
        self.assertEqual(resolved.parent, Path(incremental.DEFAULT_OUTPUT_DIR))

    def test_empty_env_falls_back_under_the_default_directory(self) -> None:
        self.assertEqual(
            incremental.resolve_output_dir({'SC_ACCEPTANCE_OUTPUT_DIR': ''}, stamp='20260101T000000Z', selection='').parent,
            Path(incremental.DEFAULT_OUTPUT_DIR),
        )

    def test_blank_env_falls_back_under_the_default_directory(self) -> None:
        self.assertEqual(
            incremental.resolve_output_dir({'SC_ACCEPTANCE_OUTPUT_DIR': '   '}, stamp='20260101T000000Z', selection='').parent,
            Path(incremental.DEFAULT_OUTPUT_DIR),
        )

    def test_explicit_env_is_used_verbatim(self) -> None:
        self.assertEqual(
            incremental.resolve_output_dir({'SC_ACCEPTANCE_OUTPUT_DIR': 'artifacts/x'}),
            Path('artifacts/x'),
        )

    def test_default_directory_is_not_the_repository_root(self) -> None:
        self.assertNotEqual(incremental.resolve_output_dir({}, stamp='20260101T000000Z'), Path('.'))

    def test_default_is_never_the_shared_directory_itself(self) -> None:
        resolved = incremental.resolve_output_dir({}, stamp='20260101T000000Z', selection='a,b')
        self.assertNotEqual(resolved, Path(incremental.DEFAULT_OUTPUT_DIR))

    def test_distinct_runs_resolve_to_distinct_directories(self) -> None:
        first = incremental.resolve_output_dir({}, stamp='20260101T000000Z', selection='a,b')
        second = incremental.resolve_output_dir({}, stamp='20260101T000001Z', selection='a,b')
        self.assertNotEqual(first, second)

    def test_distinct_selections_at_one_stamp_stay_distinct(self) -> None:
        first = incremental.resolve_output_dir({}, stamp='20260101T000000Z', selection='a')
        second = incremental.resolve_output_dir({}, stamp='20260101T000000Z', selection='b')
        self.assertNotEqual(first, second)

    def test_recorded_evidence_of_an_earlier_run_is_not_overwritten(self) -> None:
        first = incremental.resolve_output_dir({}, stamp='20260101T000000Z', selection='a,b')
        second = incremental.resolve_output_dir({}, stamp='20260102T000000Z', selection='c')
        self.assertNotEqual(first / 'summary.json', second / 'summary.json')


class RecordExistingBindingTests(unittest.TestCase):
    """Re-folding an observation must be bound and justified, never a free pass.

    A recording bug is repaired by re-applying the corrected mapping to the
    observation that was already collected, which is why this mode exists. It
    must refuse any summary that is not bound to the exact target/database, and
    it must refuse to run without an explicit justification and plan.
    """

    TARGET = "deadbeefdeadbeefdeadbeefdeadbeefdeadbeef"

    def _write(self, tmpdir: Path, **overrides) -> Path:
        document = {
            "schema": "business_entry_matrix_browser.v1",
            "target_sha": self.TARGET,
            "served_revision": self.TARGET,
            "database": "sc_demo",
            "selection": {"keys": ["menu.a", "menu.b"]},
            "entries": [{"entry": "menu.a"}, {"entry": "menu.b"}],
            "ok": True,
        }
        document.update(overrides)
        path = tmpdir / "summary.json"
        path.write_text(json.dumps(document), encoding="utf-8")
        return path

    def _call(self, tmpdir: Path, summary: Path, plan: Path | None = None):
        plan_path = plan if plan is not None else tmpdir / "plan.json"
        if plan is None:
            plan_path.write_text(json.dumps({"affected": []}), encoding="utf-8")
        return incremental.record_existing(
            summary,
            plan_path,
            run_dir=tmpdir,
            ledger=str(tmpdir / "ledger.json"),
            environment={"SC_ACCEPTANCE_TARGET_SHA": self.TARGET},
            database="sc_demo",
        )

    def test_a_missing_observation_is_refused(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(incremental.IncrementalError):
                self._call(Path(tmp), Path(tmp) / "absent.json")

    def test_an_observation_bound_to_another_target_is_refused(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(incremental.IncrementalError):
                self._call(Path(tmp), self._write(Path(tmp), target_sha="0" * 40))

    def test_an_observation_from_another_database_is_refused(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(incremental.IncrementalError):
                self._call(Path(tmp), self._write(Path(tmp), database="sc_other"))

    def test_an_observation_that_names_no_entry_is_refused(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(incremental.IncrementalError):
                self._call(Path(tmp), self._write(Path(tmp), selection={"keys": []}))

    def test_a_missing_plan_is_refused(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmpdir = Path(tmp)
            with self.assertRaises(incremental.IncrementalError):
                self._call(tmpdir, self._write(tmpdir), plan=tmpdir / "absent-plan.json")

    def test_the_reason_is_mandatory(self) -> None:
        environment = {
            "SC_ACCEPTANCE_FRONTEND_URL": "http://127.0.0.1:1",
            "SC_ACCEPTANCE_TARGET_SHA": self.TARGET,
            "ACCEPTANCE_LOGIN": "wutao",
            "ACCEPTANCE_PASSWORD": "123456",
        }
        with mock.patch.dict(os.environ, environment, clear=False):
            with self.assertRaises(incremental.IncrementalError):
                incremental.main(["--record-existing", "summary.json", "--plan", "plan.json"])


if __name__ == '__main__':
    unittest.main()
