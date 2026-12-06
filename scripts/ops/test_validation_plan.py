from __future__ import annotations

import unittest
import subprocess
import tempfile
from pathlib import Path
from unittest.mock import patch

from scripts.ops import validation_plan


BASE = "a" * 40
HEAD = "b" * 40
TREE = "e" * 40


def source_plan(**overrides):
    row = {
        "schema": "change_impact_plan.v2",
        "identity": {"base": BASE, "head": HEAD},
        "status": "planned",
        "change_facts": [{"id": "cf:1", "path": "docs/example.md"}],
        "obligations": [{
            "id": "L4.docs",
            "layer": "L4",
            "required_assertions": ["docs.links_and_governance"],
            "sources": ["docs/example.md"],
        }],
        "checks": [{
            "id": "delivery.docs_links",
            "entrypoint": "make verify.docs.links",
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
            ["delivery.docs_links", "validation.execution_decision"],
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

    def test_skip_requires_reverse_condition(self):
        source = source_plan()
        source["layer_disposition"][0].pop("reverse_condition")
        plan = validation_plan.normalize_plan(source, stage="local", tree_sha=TREE)
        self.assertEqual(plan["status"], "blocked")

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


if __name__ == "__main__":
    unittest.main()
