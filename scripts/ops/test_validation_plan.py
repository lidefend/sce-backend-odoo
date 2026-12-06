from __future__ import annotations

import unittest
import subprocess
import tempfile
import json
import io
import os
from contextlib import redirect_stdout, contextmanager
from pathlib import Path
from unittest.mock import patch

from scripts.ops import validation_plan


BASE = "a" * 40
HEAD = "b" * 40
TREE = "e" * 40


@contextmanager
def real_planner_repository():
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        def git(*args):
            return subprocess.check_output(["git", *args], cwd=root, text=True).strip()
        git("init", "-q")
        git("config", "user.name", "Test")
        git("config", "user.email", "test@example.invalid")
        (root / "example.md").write_text("initial\n")
        git("add", "example.md")
        git("commit", "-qm", "initial")
        with patch.object(validation_plan, "ROOT", root), patch.object(validation_plan.change_impact_planner, "ROOT", root):
            yield root, git


def source_plan(**overrides):
    row = {
        "schema": "change_impact_plan.v2",
        "identity": {"base": BASE, "head": HEAD},
        "status": "planned",
        "change_facts": [{"id": "cf:1", "path": "docs/example.md", "obligation_ids": ["L4.docs"]}],
        "obligations": [{
            "id": "L4.docs",
            "layer": "L4",
            "required_assertions": ["docs.links_and_governance"],
            "sources": ["docs/example.md"],
        }],
        "checks": [{
            "id": "delivery.docs_links",
            "entrypoint": "ENV=dev make verify.docs.links",
            "covers": ["docs.links_and_governance"],
            "covered_assertions": ["docs.links_and_governance"],
        }],
        "decisions": [{
            "check_id": "delivery.docs_links",
            "decision": "RUN",
            "reason": "no matching current evidence",
            "input_fingerprint": "c" * 64,
            "source_fingerprint": None,
            "assertion_closure": True,
        }],
        "unknowns": [],
        "uncovered_assertions": [],
        "coverage": {
            "required_obligations": 1,
            "covered_obligations": 1,
            "required_assertions": 1,
            "covered_assertions": 1,
            "assertion_closure": True,
        },
        "layer_disposition": [
            {"layer": layer, "state": "not_applicable", "reason": "none", "reverse_condition": "semantic change"}
            for layer in ("L1", "L2", "L3")
        ],
        "cutover_eligible": False,
    }
    row.update(overrides)
    return row


class ValidationPlanTests(unittest.TestCase):
    def test_real_same_base_and_head_produces_no_changes_without_test_pass(self):
        with real_planner_repository() as (_, git):
            head = git("rev-parse", "HEAD")
            source = validation_plan.change_impact_planner.plan_from_git(base=head, head=head)
            self.assertEqual(source["status"], "passed")
            self.assertNotIn("assertion_closure", source["coverage"])
            self.assertNotIn("uncovered_assertions", source)
            plan = validation_plan.build_plan(base=head, head=head, stage="local")
            self.assertEqual(plan["status"], "no_changes")
            self.assertEqual(plan["checks"], [])
            self.assertEqual(plan["obligations"], [])
            self.assertEqual(plan["coverage"]["decision_counts"], {"run": 0, "reuse": 0, "skip": 3, "block": 0})
            self.assertNotIn("assertion_closure", plan["coverage"])

    def test_real_distinct_commits_with_same_tree_produce_no_changes(self):
        with real_planner_repository() as (_, git):
            base = git("rev-parse", "HEAD")
            git("commit", "--allow-empty", "-qm", "metadata only commit")
            head = git("rev-parse", "HEAD")
            self.assertNotEqual(base, head)
            plan = validation_plan.build_plan(base=base, head=head, stage="pr")
            self.assertEqual(plan["status"], "no_changes")

    def test_real_changed_candidate_still_requires_assertion_coverage(self):
        with real_planner_repository() as (root, git):
            base = git("rev-parse", "HEAD")
            (root / "example.md").write_text("changed\n")
            git("add", "example.md")
            git("commit", "-qm", "change document")
            head = git("rev-parse", "HEAD")
            plan = validation_plan.build_plan(base=base, head=head, stage="local")
            self.assertEqual(plan["status"], "planned")
            self.assertTrue(plan["obligations"])
            source = validation_plan.change_impact_planner.plan_from_git(base=base, head=head)
            source["checks"][0]["covered_assertions"] = []
            self.assertEqual(validation_plan.normalize_plan(source, stage="local", tree_sha=git("rev-parse", "HEAD^{tree}"))["status"], "blocked")

    def test_empty_semantic_result_cannot_hide_real_git_changes(self):
        for mode in ("committed", "staged", "unstaged", "untracked"):
            with self.subTest(mode=mode), real_planner_repository() as (root, git):
                base = git("rev-parse", "HEAD")
                (root / ("new.md" if mode == "untracked" else "example.md")).write_text("changed")
                if mode in ("committed", "staged"):
                    git("add", "example.md")
                if mode == "committed":
                    git("commit", "-qm", "change")
                head = git("rev-parse", "HEAD")
                source = validation_plan.change_impact_planner.analyze_change_set([], base=base, head=head)
                with patch.object(validation_plan.change_impact_planner, "plan_from_git", return_value=source):
                    plan = validation_plan.build_plan(base=base, head=head, stage="local", worktree=mode != "committed")
                self.assertEqual(plan["status"], "blocked")

    def test_empty_source_requires_independent_scope_proof_and_complete_layers(self):
        source = validation_plan.change_impact_planner.analyze_change_set([], base=BASE, head=HEAD)
        self.assertEqual(validation_plan.normalize_plan(source, stage="local", tree_sha=TREE)["status"], "blocked")
        for changed in ("missing_layer", "required_layer", "nonzero_coverage", "hidden_decision"):
            with self.subTest(changed=changed):
                source = validation_plan.change_impact_planner.analyze_change_set([], base=BASE, head=HEAD)
                if changed == "missing_layer":
                    source["layer_disposition"].pop()
                elif changed == "required_layer":
                    source["layer_disposition"][0]["state"] = "required"
                elif changed == "nonzero_coverage":
                    source["coverage"]["required_assertions"] = 1
                else:
                    source["decisions"].append({"check_id": "hidden", "decision": "RUN"})
                    source["uncovered_assertions"] = []
                self.assertEqual(validation_plan.normalize_plan(source, stage="local", tree_sha=TREE, no_changes_verified=True)["status"], "blocked")

    def test_mixed_mapped_and_unmapped_facts_block(self):
        source = source_plan()
        source["change_facts"].append({"path": "unmapped.py", "obligation_ids": []})
        plan = validation_plan.normalize_plan(source, stage="local", tree_sha=TREE)
        self.assertEqual(plan["status"], "blocked")
        self.assertTrue(any("unmapped.py" in row["reason"] for row in plan["decisions"] if row["decision"] == "BLOCK"))

    def test_obligationless_fact_requires_explicit_na_reason_and_reverse_trigger(self):
        valid = {"state": "not_applicable", "reason": "declared non-executable artifact", "reverse_condition": "artifact becomes a validation input"}
        for disposition in (None, {}, {"state": "not_applicable"}, {**valid, "reason": ""}, {**valid, "reverse_condition": ""}, valid):
            with self.subTest(disposition=disposition):
                source = source_plan()
                source["change_facts"].append({"path": "artifact.txt", "obligation_ids": [], "verification_disposition": disposition})
                plan = validation_plan.normalize_plan(source, stage="local", tree_sha=TREE)
                self.assertEqual(plan["status"], "planned" if disposition == valid else "blocked")
                if disposition == valid:
                    self.assertTrue(any(row.get("scope") == "change_fact" and row["decision"] == "SKIP" for row in plan["decisions"]))

    def test_fact_cannot_declare_both_obligations_and_na(self):
        source = source_plan()
        source["change_facts"][0]["verification_disposition"] = {"state": "not_applicable", "reason": "none", "reverse_condition": "change"}
        self.assertEqual(validation_plan.normalize_plan(source, stage="local", tree_sha=TREE)["status"], "blocked")

    def test_normalizes_run_and_layer_skip_decisions(self):
        plan = validation_plan.normalize_plan(source_plan(), stage="pr", tree_sha=TREE)
        self.assertEqual(plan["schema"], "sce.validation.plan.v1")
        self.assertEqual(plan["status"], "planned")
        self.assertEqual(plan["coverage"]["decision_counts"], {
            "run": 1, "reuse": 0, "skip": 3, "block": 0,
        })
        self.assertEqual(
            [row["check_id"] for row in plan["decisions"] if row["decision"] == "SKIP"],
            ["validation.layer.l1", "validation.layer.l2", "validation.layer.l3"],
        )

    def test_unknown_or_uncovered_assertion_blocks(self):
        plan = validation_plan.normalize_plan(source_plan(
            unknowns=["frontend/apps/web/src/a.ts: unknown symbol"],
            uncovered_assertions=["page.affected_surface_rendered"],
        ), stage="local", tree_sha=TREE)
        self.assertEqual(plan["status"], "blocked")
        self.assertEqual(plan["coverage"]["decision_counts"]["block"], 2)

    def test_reuse_decision_preserves_evidence_identity(self):
        source = source_plan()
        source["decisions"][0] = {
            **source["decisions"][0],
            "decision": "REUSE",
            "source_fingerprint": "c" * 64,
        }
        plan = validation_plan.normalize_plan(source, stage="release", tree_sha=TREE)
        self.assertEqual(plan["decisions"][0]["decision"], "REUSE")
        self.assertEqual(plan["decisions"][0]["evidence_fingerprint"], "c" * 64)

    def test_plan_digest_is_stable_and_stage_specific(self):
        first = validation_plan.normalize_plan(source_plan(), stage="local", tree_sha=TREE)
        second = validation_plan.normalize_plan(source_plan(), stage="local", tree_sha=TREE)
        release = validation_plan.normalize_plan(source_plan(), stage="release", tree_sha=TREE)
        self.assertEqual(first["identity"]["plan_sha256"], second["identity"]["plan_sha256"])
        self.assertNotEqual(first["identity"]["plan_sha256"], release["identity"]["plan_sha256"])

    def test_rejects_partial_or_unknown_source_identity(self):
        with self.assertRaisesRegex(ValueError, "full lowercase"):
            validation_plan.normalize_plan(source_plan(
                identity={"base": "main", "head": HEAD},
            ), stage="pr", tree_sha=TREE)
        with self.assertRaisesRegex(ValueError, "change_impact_plan.v2"):
            validation_plan.normalize_plan(source_plan(schema="other"), stage="pr", tree_sha=TREE)
        with self.assertRaisesRegex(ValueError, "tree SHA"):
            validation_plan.normalize_plan(source_plan(), stage="pr", tree_sha="")

    def test_obligations_without_decisions_fail_closed(self):
        plan = validation_plan.normalize_plan(
            source_plan(decisions=[]),
            stage="pr",
            tree_sha=TREE,
        )
        self.assertEqual(plan["status"], "blocked")
        self.assertEqual(
            [row["check_id"] for row in plan["decisions"] if row["decision"] == "BLOCK"],
            ["delivery.docs_links", "validation.execution_decision", "validation.obligation.coverage"],
        )

    def test_blocked_source_cannot_become_planned(self):
        plan = validation_plan.normalize_plan(source_plan(status="blocked"), stage="local", tree_sha=TREE)
        self.assertEqual(plan["status"], "blocked")

    def test_malformed_decisions_are_not_discarded(self):
        for decisions in ([None], [{"decision": "SKIP", "check_id": "delivery.docs_links"}]):
            with self.subTest(decisions=decisions):
                plan = validation_plan.normalize_plan(source_plan(decisions=decisions), stage="local", tree_sha=TREE)
                self.assertEqual(plan["status"], "blocked")
        with self.assertRaises(ValueError):
            validation_plan.normalize_plan(source_plan(decisions={}), stage="local", tree_sha=TREE)

    def test_reuse_requires_matching_complete_evidence(self):
        for changes in ({"source_fingerprint": "d" * 64}, {"assertion_closure": False}, {"input_fingerprint": ""}):
            with self.subTest(changes=changes):
                source = source_plan()
                source["decisions"][0].update(decision="REUSE", source_fingerprint="c" * 64)
                source["decisions"][0].update(changes)
                plan = validation_plan.normalize_plan(source, stage="local", tree_sha=TREE)
                self.assertEqual(plan["status"], "blocked")
                self.assertEqual(plan["coverage"]["decision_counts"]["reuse"], 0)

    def test_duplicate_and_unknown_checks_block(self):
        for check_id in ("delivery.docs_links", "unknown.check"):
            source = source_plan()
            source["decisions"].append({**source["decisions"][0], "check_id": check_id})
            plan = validation_plan.normalize_plan(source, stage="local", tree_sha=TREE)
            self.assertEqual(plan["status"], "blocked")
            self.assertTrue(all(row["decision"] == "BLOCK" for row in plan["decisions"] if row["check_id"] == check_id))

    def test_duplicate_check_definitions_with_different_assertions_block(self):
        source = source_plan()
        source["checks"].append({**source["checks"][0], "covered_assertions": ["different.assertion"]})
        plan = validation_plan.normalize_plan(source, stage="local", tree_sha=TREE)
        self.assertEqual(plan["status"], "blocked")
        self.assertEqual(len(plan["checks"]), 2)  # Preserve invalid input for diagnosis.
        self.assertTrue(any(row["reason"] == "duplicate check definition" for row in plan["decisions"]))
        self.assertFalse(any(row["decision"] == "RUN" for row in plan["decisions"]))

    def test_check_and_decision_ids_require_nonempty_strings(self):
        for invalid in (None, "", "  ", 1, True, [], {}, " padded "):
            for collection, key in (("checks", "id"), ("decisions", "check_id")):
                with self.subTest(invalid=invalid, collection=collection):
                    source = source_plan()
                    source[collection][0][key] = invalid
                    plan = validation_plan.normalize_plan(source, stage="local", tree_sha=TREE)
                    self.assertEqual(plan["status"], "blocked")

    def test_layer_dispositions_fail_closed_independently_of_source_status(self):
        for dispositions in (
            None, {}, "invalid", [None], [1],
            [{"layer": "L1", "state": "unknown"}],
            [{"layer": "L1", "state": "blocked_unknown"}],
            [{"layer": "L1", "state": "required"}],
            [{"layer": 1, "state": "required"}],
            [{"layer": "L99", "state": "required"}],
            [{"layer": "L1", "state": "not_applicable", "reverse_condition": "change"}],
            [{"layer": "L1", "state": "not_applicable", "reason": "none", "reverse_condition": 1}],
        ):
            with self.subTest(dispositions=dispositions):
                plan = validation_plan.normalize_plan(source_plan(layer_disposition=dispositions), stage="local", tree_sha=TREE)
                self.assertEqual(plan["source_plan"]["status"], "planned")
                self.assertEqual(plan["status"], "blocked")

    def test_required_layer_with_obligation_is_preserved(self):
        source = source_plan()
        source["layer_disposition"].append({"layer": "L4", "state": "required"})
        plan = validation_plan.normalize_plan(source, stage="local", tree_sha=TREE)
        self.assertEqual(plan["status"], "planned")
        self.assertEqual(plan["obligations"], source["obligations"])

    def test_duplicate_layer_blocks_and_removes_skip(self):
        source = source_plan()
        source["layer_disposition"].append(dict(source["layer_disposition"][0]))
        plan = validation_plan.normalize_plan(source, stage="local", tree_sha=TREE)
        rows = [row for row in plan["decisions"] if row["check_id"] == "validation.layer.l1"]
        self.assertEqual([row["decision"] for row in rows], ["BLOCK"])

    def test_layer_skip_cannot_hide_obligation(self):
        source = source_plan()
        source["layer_disposition"].append({"layer": "L4", "state": "not_applicable", "reason": "none", "reverse_condition": "change"})
        plan = validation_plan.normalize_plan(source, stage="local", tree_sha=TREE)
        self.assertEqual(plan["status"], "blocked")

    def test_all_stages_bind_distinct_identity_but_do_not_invent_stage_scope(self):
        plans = [validation_plan.normalize_plan(source_plan(), stage=stage, tree_sha=TREE) for stage in validation_plan.STAGES]
        self.assertEqual(len({p["identity"]["plan_sha256"] for p in plans}), 3)
        for stage, plan in zip(validation_plan.STAGES, plans):
            self.assertEqual(plan["identity"]["stage"], stage)
            self.assertEqual(plan["checks"], source_plan()["checks"])
            self.assertEqual(plan["obligations"], source_plan()["obligations"])
            self.assertTrue(all(row["stage"] == stage for row in plan["decisions"]))
            self.assertFalse(plan["cutover_eligible"])

    def test_cli_emits_both_plans_from_one_semantic_analysis(self):
        source = source_plan()
        def git(*args):
            return TREE if args[-1].endswith("^{tree}") else BASE if args[-1] == BASE else HEAD
        with tempfile.TemporaryDirectory() as directory, patch.object(validation_plan, "_git", side_effect=git), patch.object(
            validation_plan.change_impact_planner, "plan_from_git", return_value=source,
        ) as analyze, redirect_stdout(io.StringIO()):
            output, raw = Path(directory) / "plan.json", Path(directory) / "source.json"
            result = validation_plan.main(["--base", BASE, "--head", HEAD, "--stage", "local", "--output", str(output), "--source-output", str(raw)])
            self.assertEqual(result, 0)
            analyze.assert_called_once()
            self.assertEqual(json.loads(raw.read_text()), source)
            plan = json.loads(output.read_text())
            self.assertEqual(plan["source_plan"]["shape"], validation_plan._canonical_sha(source))

    def test_both_make_entrypoints_share_one_adapter_command(self):
        # This is an isolated Make contract, not a recursive continuation of the
        # caller's plan. GNU Make exports both MAKEFLAGS and command-line vars.
        env = {key: value for key, value in os.environ.items()
               if key not in {"MAKEFLAGS", "MFLAGS", "MAKEOVERRIDES"}
               and not key.startswith(("VALIDATION_", "CHANGE_IMPACT_"))}
        result = subprocess.run([
            "make", "--no-print-directory", "-n", "verification.change-impact.plan", "verification.validation.plan",
            "CHANGE_IMPACT_BASE=" + BASE, "CHANGE_IMPACT_OUTPUT=.runtime/raw.json",
            "CHANGE_IMPACT_GRAPH_OUTPUT=.runtime/graph.json",
        ], cwd=validation_plan.ROOT, capture_output=True, text=True, env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.count("python3 scripts/ops/validation_plan.py"), 1)
        self.assertNotIn("python3 scripts/ops/change_impact_planner.py", result.stdout)
        self.assertIn('--source-output ".runtime/raw.json"', result.stdout)
        self.assertIn('--graph-output ".runtime/graph.json"', result.stdout)

    def test_output_alias_is_rejected_before_analysis(self):
        with patch.object(validation_plan.change_impact_planner, "plan_from_git") as analyze:
            with self.assertRaises(SystemExit):
                validation_plan.main(["--base", BASE, "--stage", "local", "--output", "same.json", "--source-output", "same.json"])
            analyze.assert_not_called()

    def test_source_identity_must_match_resolved_candidate(self):
        with patch.object(validation_plan, "_git", side_effect=[BASE, HEAD, TREE]), patch.object(
            validation_plan.change_impact_planner, "plan_from_git", return_value=source_plan(identity={"base": HEAD, "head": HEAD}),
        ):
            with self.assertRaisesRegex(ValueError, "different candidate identity"):
                validation_plan.build_plan(base=BASE, head=HEAD, stage="local")

    def test_changes_during_planning_reject_without_publishing_output(self):
        for mutation in ("unstaged", "staged", "untracked", "head"):
            with self.subTest(mutation=mutation), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                def git(*args):
                    return subprocess.check_output(["git", *args], cwd=root, text=True).strip()
                git("init", "-q")
                (root / "tracked.md").write_text("initial")
                git("add", "tracked.md")
                git("-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "initial")
                base = git("rev-parse", "HEAD")
                def analyze(**kwargs):
                    kwargs["graph_output"].write_text('{"new_graph": true}')
                    if mutation == "head":
                        git("-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "--allow-empty", "-qm", "new head")
                    else:
                        (root / ("new.md" if mutation == "untracked" else "tracked.md")).write_text("changed during analysis")
                        if mutation == "staged":
                            git("add", "tracked.md")
                    return source_plan(identity={"base": base, "head": base})
                with patch.object(validation_plan, "ROOT", root), patch.object(validation_plan.change_impact_planner, "plan_from_git", side_effect=analyze):
                    output_root = root / ".git" / "outputs"
                    output_root.mkdir()
                    raw, plan, graph = [output_root / name for name in ("raw.json", "plan.json", "graph.json")]
                    for destination in (raw, plan, graph):
                        destination.write_text("previous valid output")
                    with self.assertRaisesRegex(ValueError, "worktree changed while planning"):
                        validation_plan.build_plan(base=base, head=base, stage="local", worktree=True,
                                                   source_output=raw, output=plan, graph_output=graph)
                    for destination in (raw, plan, graph):
                        self.assertEqual(destination.read_text(), "previous valid output")
                    self.assertEqual(sorted(p.name for p in output_root.iterdir()), ["graph.json", "plan.json", "raw.json"])

    def test_skip_requires_reverse_condition(self):
        source = source_plan()
        source["layer_disposition"][0].pop("reverse_condition")
        plan = validation_plan.normalize_plan(source, stage="local", tree_sha=TREE)
        self.assertEqual(plan["status"], "blocked")

    def assert_missing_layer_blocks(self, layer):
        source = source_plan()
        source["layer_disposition"] = [r for r in source["layer_disposition"] if r["layer"] != layer]
        plan = validation_plan.normalize_plan(source, stage="local", tree_sha=TREE)
        self.assertEqual(plan["status"], "blocked")
        self.assertTrue(any(r["check_id"] == f"validation.layer.{layer.lower()}" and r["decision"] == "BLOCK" for r in plan["decisions"]))

    def test_missing_l1_blocks(self):
        self.assert_missing_layer_blocks("L1")

    def test_missing_l2_blocks(self):
        self.assert_missing_layer_blocks("L2")

    def test_missing_l3_blocks(self):
        self.assert_missing_layer_blocks("L3")

    def test_l4_obligation_does_not_require_l4_disposition(self):
        self.assertEqual(validation_plan.normalize_plan(source_plan(), stage="local", tree_sha=TREE)["status"], "planned")

    def test_malformed_obligations_block_even_with_claimed_closure(self):
        for row in ({}, None, "obligation", 42):
            with self.subTest(row=row):
                source = source_plan()
                source["obligations"].append(row)
                self.assertEqual(validation_plan.normalize_plan(source, stage="local", tree_sha=TREE)["status"], "blocked")

    def test_obligation_structure_and_assertion_sets_are_required(self):
        for key, values in {
            "id": (None, "", 1), "layer": (None, "L99", []),
            "required_assertions": (None, [], "assertion", [""], [1], ["same", "same"]),
            "sources": (None, [], ["unknown.py"], [1]),
        }.items():
            for value in values:
                with self.subTest(key=key, value=value):
                    source = source_plan()
                    source["obligations"][0][key] = value
                    self.assertEqual(validation_plan.normalize_plan(source, stage="local", tree_sha=TREE)["status"], "blocked")

    def test_duplicate_obligation_ids_block_including_conflicting_assertions(self):
        for assertions in (["docs.links_and_governance"], ["different.assertion"]):
            source = source_plan()
            source["obligations"].append({**source["obligations"][0], "required_assertions": assertions})
            plan = validation_plan.normalize_plan(source, stage="local", tree_sha=TREE)
            self.assertEqual(plan["status"], "blocked")
            self.assertTrue(any("duplicate obligation" in r["reason"] for r in plan["decisions"]))

    def test_missing_obligation_for_change_fact_blocks(self):
        plan = validation_plan.normalize_plan(source_plan(obligations=[]), stage="local", tree_sha=TREE)
        self.assertEqual(plan["status"], "blocked")

    def test_obligation_source_requires_actual_fact_reference(self):
        source = source_plan()
        source["change_facts"][0]["obligation_ids"] = []
        self.assertEqual(validation_plan.normalize_plan(source, stage="local", tree_sha=TREE)["status"], "blocked")

    def test_uncovered_obligation_blocks_even_when_source_claims_closure(self):
        source = source_plan()
        source["obligations"][0]["required_assertions"].append("not.covered")
        self.assertEqual(validation_plan.normalize_plan(source, stage="local", tree_sha=TREE)["status"], "blocked")

    def test_check_coverage_must_match_its_declared_assertions_and_target(self):
        for changes in ({"covers": []}, {"covered_assertions": []}, {"entrypoint": ""}, {"entrypoint": "make unknown.target"}, {"covers": ["unrelated"]}, {"covered_assertions": [1]}):
            with self.subTest(changes=changes):
                source = source_plan()
                source["checks"][0].update(changes)
                self.assertEqual(validation_plan.normalize_plan(source, stage="local", tree_sha=TREE)["status"], "blocked")

    def test_three_outputs_publish_only_after_successful_validation(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            raw, plan, graph = [root / name for name in ("raw.json", "plan.json", "graph.json")]
            def analyze(**kwargs):
                self.assertNotEqual(kwargs["graph_output"], graph)
                self.assertFalse(any(p.exists() for p in (raw, plan, graph)))
                kwargs["graph_output"].write_text('{"graph": "valid"}')
                return source_plan()
            with patch.object(validation_plan, "_git", side_effect=[BASE, HEAD, TREE]), patch.object(validation_plan.change_impact_planner, "plan_from_git", side_effect=analyze) as planner:
                validation_plan.build_plan(base=BASE, head=HEAD, stage="local", source_output=raw, output=plan, graph_output=graph)
                planner.assert_called_once()
            self.assertEqual(json.loads(graph.read_text()), {"graph": "valid"})
            self.assertEqual(json.loads(raw.read_text()), source_plan())
            self.assertEqual(json.loads(plan.read_text())["status"], "planned")
            self.assertEqual(len(list(root.iterdir())), 3)

    def test_blocked_plan_leaves_all_outputs_unchanged(self):
        with tempfile.TemporaryDirectory() as directory:
            outputs = [Path(directory) / name for name in ("raw.json", "plan.json", "graph.json")]
            for path in outputs:
                path.write_text("old")
            def analyze(**kwargs):
                kwargs["graph_output"].write_text('{}')
                return source_plan(obligations=[{}])
            with patch.object(validation_plan, "_git", side_effect=[BASE, HEAD, TREE]), patch.object(validation_plan.change_impact_planner, "plan_from_git", side_effect=analyze):
                result = validation_plan.build_plan(base=BASE, head=HEAD, stage="local", source_output=outputs[0], output=outputs[1], graph_output=outputs[2])
            self.assertEqual(result["status"], "blocked")
            self.assertEqual([p.read_text() for p in outputs], ["old"] * 3)

    def test_graphless_analysis_replaces_stale_graph_with_explicit_null(self):
        with tempfile.TemporaryDirectory() as directory:
            graph = Path(directory) / "graph.json"
            graph.write_text('{"old": true}')
            with patch.object(validation_plan, "_git", side_effect=[BASE, HEAD, TREE]), patch.object(validation_plan.change_impact_planner, "plan_from_git", return_value=source_plan(semantic_graph=None)):
                validation_plan.build_plan(base=BASE, head=HEAD, stage="local", graph_output=graph)
            self.assertIsNone(json.loads(graph.read_text()))

    def test_publication_error_restores_prior_outputs_and_removes_new_files(self):
        for existing in (True, False):
            with self.subTest(existing=existing), tempfile.TemporaryDirectory() as directory:
                outputs = {Path(directory) / name: b"new" for name in ("raw.json", "plan.json", "graph.json")}
                if existing:
                    for path in outputs:
                        path.write_bytes(b"old")
                replace = validation_plan.os.replace
                def failing_replace(source, destination):
                    if destination.name == "graph.json":
                        raise OSError("injected publication failure")
                    return replace(source, destination)
                with patch.object(validation_plan.os, "replace", side_effect=failing_replace), self.assertRaises(OSError):
                    validation_plan._publish_outputs(outputs)
                if existing:
                    self.assertEqual([p.read_bytes() for p in outputs], [b"old"] * 3)
                else:
                    self.assertEqual(list(Path(directory).iterdir()), [])
                self.assertFalse(list(Path(directory).glob('.validation-*')))

    def test_worktree_identity_tracks_bytes_not_only_semantics(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            def git(*args):
                subprocess.run(["git", *args], cwd=root, check=True, capture_output=True)
            git("init")
            (root / "tracked.md").write_text("original")
            git("add", "tracked.md")
            git("-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-m", "fixture")
            with patch.object(validation_plan, "ROOT", root):
                original = validation_plan._worktree_digest()
                (root / "tracked.md").write_text("changed")
                changed = validation_plan._worktree_digest()
                self.assertNotEqual(original, changed)
                git("add", "tracked.md")
                self.assertEqual(changed, validation_plan._worktree_digest())
                (root / "new.md").write_text("untracked one")
                first = validation_plan._worktree_digest()
                (root / "new.md").write_text("untracked two")
                self.assertNotEqual(first, validation_plan._worktree_digest())

    def test_cli_blocked_plan_has_nonzero_exit(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(validation_plan, "build_plan", return_value=
            validation_plan.normalize_plan(source_plan(status="blocked"), stage="local", tree_sha=TREE)
        ):
            self.assertEqual(validation_plan.main(["--base", BASE, "--stage", "local", "--output", str(Path(directory) / "plan.json")]), 1)

    def test_real_script_help_without_pythonpath(self):
        result = subprocess.run(["python3", str(Path(validation_plan.__file__)), "--help"], cwd="/", capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)


class LocalConsumptionTests(unittest.TestCase):
    @contextmanager
    def published(self, changed=True):
        with real_planner_repository() as (root, git), tempfile.TemporaryDirectory() as output:
            base = git("rev-parse", "HEAD")
            if changed:
                (root / "example.md").write_text("changed\n")
                git("commit", "-qam", "change")
            plan_path, source_path = Path(output) / "plan.json", Path(output) / "source.json"
            plan = validation_plan.build_plan(base=base, head="HEAD", stage="local",
                                               output=plan_path, source_output=source_path)
            self.assertNotEqual(plan["status"], "blocked")
            yield root, git, base, plan_path, source_path

    def consume(self, root, base, plan, source):
        return validation_plan.load_local_consumption(plan, source, root=root, base=base)

    def rewrite(self, plan, source, mutate):
        raw = json.loads(source.read_text())
        mutate(raw)
        source.write_text(json.dumps(raw))
        identity = json.loads(plan.read_text())["identity"]
        plan.write_text(json.dumps(validation_plan.normalize_plan(raw, stage="local",
                                                                  tree_sha=identity["tree_sha"])))

    def test_real_plan_consumed_without_second_semantic_analysis(self):
        with self.published() as (root, git, base, plan, source):
            with patch.object(validation_plan.change_impact_planner, "plan_from_git",
                              side_effect=AssertionError("second analysis")):
                value = self.consume(root, base, plan, source)
            self.assertEqual(value["targets"], ["verify.docs.links"])
            self.assertEqual(value["changed_paths"], ["example.md"])
            self.assertFalse(value["assertion_execution_proven"])
            self.assertFalse(value["cutover_eligible"])

    def test_real_empty_plan_consumed_without_fake_execution(self):
        with self.published(False) as (root, git, base, plan, source):
            value = self.consume(root, base, plan, source)
            self.assertEqual(value["targets"], [])
            self.assertEqual(value["strict_evidence_status"], "not_collected")

    def test_dirty_staged_and_untracked_candidates_block(self):
        for mode in ("unstaged", "staged", "untracked"):
            with self.subTest(mode=mode), self.published() as (root, git, base, plan, source):
                (root / ("new.md" if mode == "untracked" else "example.md")).write_text("later")
                if mode == "staged":
                    git("add", ".")
                with self.assertRaisesRegex(ValueError, "clean committed"):
                    self.consume(root, base, plan, source)

    def test_identity_stage_digest_and_source_pair_mismatch_block(self):
        for field in ("head_sha", "base_sha", "tree_sha", "stage", "plan_sha256"):
            with self.subTest(field=field), self.published() as (root, git, base, plan, source):
                raw = json.loads(plan.read_text()); raw["identity"][field] = "pr" if field == "stage" else "0" * 40
                plan.write_text(json.dumps(raw))
                with self.assertRaises(ValueError):
                    self.consume(root, base, plan, source)
        with self.published() as (root, git, base, plan, source):
            raw = json.loads(source.read_text()); raw["unknowns"] = ["unresolved"]
            source.write_text(json.dumps(raw))
            with self.assertRaises(ValueError):
                self.consume(root, base, plan, source)

    def test_reuse_requires_certified_source_not_planner_verdict(self):
        with self.published() as (root, git, base, plan, source):
            def change(raw):
                row = raw["decisions"][0]
                row.update(decision="REUSE", source_fingerprint=row["input_fingerprint"], assertion_closure=True)
            self.rewrite(plan, source, change)
            with self.assertRaisesRegex(ValueError, "certified Local"):
                self.consume(root, base, plan, source)

    def test_rehashed_omitted_change_fact_blocks(self):
        with self.published() as (root, git, base, plan, source):
            # Valid source relationships for a different path still cannot hide
            # the actual Git change. Rehashing is not source-scope certification.
            def change(raw):
                raw["change_facts"][0]["path"] = "omitted.md"
                for obligation in raw["obligations"]:
                    obligation["sources"] = ["omitted.md"]
            self.rewrite(plan, source, change)
            with self.assertRaisesRegex(ValueError, "complete Git"):
                self.consume(root, base, plan, source)

    def test_unsupported_kind_and_duplicate_json_block(self):
        with self.published() as (root, git, base, plan, source):
            self.rewrite(plan, source, lambda raw: raw["checks"][0].update(kind="make-runtime"))
            with self.assertRaisesRegex(ValueError, "unmapped Local"):
                self.consume(root, base, plan, source)
        with self.published() as (root, git, base, plan, source):
            plan.write_text('{"schema":"one","schema":"two"}')
            with self.assertRaisesRegex(ValueError, "duplicate"):
                self.consume(root, base, plan, source)

    def test_candidate_changes_after_consumption_block(self):
        for change_head in (False, True):
            with self.subTest(head=change_head), self.published() as (root, git, base, plan, source):
                value = self.consume(root, base, plan, source)
                if change_head:
                    git("commit", "--allow-empty", "-qm", "head moved")
                else:
                    (root / "example.md").write_text("after consumption")
                with self.assertRaisesRegex(ValueError, "candidate changed"):
                    validation_plan.verify_local_candidate(value, root)


if __name__ == "__main__":
    unittest.main()
