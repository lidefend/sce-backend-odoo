from __future__ import annotations

import copy
import hashlib
import json
import re
import unittest
from pathlib import Path

from scripts.ci import product_fact_closure_evidence as evidence


ROOT = Path(__file__).resolve().parents[2]
HEAD = "a" * 40
DATABASE = "sc_test_0123456789ab_0123456789ab"


def fixture(
    *,
    configuration_scope=None,
    native_field_scope=None,
    published_snapshot_checked=False,
    log_suffix=b"",
):
    identity = evidence.identity()
    alignment = {
        "centers": 1,
        "database": DATABASE,
        "direct_menus": 1,
        "installed_module": "smart_construction_core",
        "obligations": [
            "database_installation",
            "installed_facts_to_generated_contract",
        ],
        "published_snapshot_checked": published_snapshot_checked,
        "result": "matched",
        "roles": 19,
        "scenario_entries": 1,
        "scenarios": 1,
    }
    log = (
        f"2026-12-06 08:00:00,000 1 INFO {DATABASE} "
        "odoo.addons.smart_construction_core.tests."
        "test_scenario_direct_entry_initialization: Starting "
        "TestScenarioDirectInitialization."
        "test_installed_database_facts_match_contract ...\n"
        f"2026-12-06 08:00:01,000 1 INFO {DATABASE} "
        "odoo.tests.result: 0 failed, 0 error(s) of 1 tests\n"
        "CONFIG_FACT_ALIGNMENT="
        + json.dumps(alignment, sort_keys=True)
        + "\n"
    ).encode() + log_suffix
    (
        configuration_scope,
        native_field_scope,
        scope_sha256,
    ) = evidence.scope_identity(
        configuration_scope,
        native_field_scope,
    )
    receipt = {
        "attempt_database": DATABASE,
        "cases": [identity["case"]],
        "cleanup": "removed_exact_carrier",
        "configuration_fact_scope": configuration_scope,
        "count": 1,
        "dirty": "",
        "execution_order": [identity["case"]],
        "fresh_database": True,
        "head": HEAD,
        "image_unchanged": True,
        "log_sha256": hashlib.sha256(log).hexdigest(),
        "module": "smart_construction_core",
        "native_field_scope": native_field_scope,
        "profile_unchanged": True,
        "schema": "local-test-execution/v1",
        "scope_sha256": scope_sha256,
        "source_unchanged": True,
        "status": "passed",
        "tags": identity["tag"],
        "test_surface_unchanged": True,
    }
    return receipt, log


class ProductFactClosureEvidenceTests(unittest.TestCase):
    def test_valid_evidence_preserves_published_snapshot_observation(self):
        for checked in (False, True):
            with self.subTest(checked=checked):
                receipt, log = fixture(
                    published_snapshot_checked=checked
                )
                result = evidence.validate_evidence(
                    json.dumps(receipt).encode(),
                    log,
                    expected_head=HEAD,
                )
                self.assertEqual(result["status"], "VERIFIED")
                self.assertEqual(
                    result["published_snapshot_checked"],
                    checked,
                )
                self.assertEqual(result["configuration_fact_scope"], None)
                self.assertEqual(result["native_field_scope"], None)

    def test_exact_scopes_are_bound_to_the_receipt(self):
        configuration = {"paths": ["views/a.xml"]}
        native = {"modules": [{"module": "smart_construction_core"}]}
        receipt, log = fixture(
            configuration_scope=configuration,
            native_field_scope=native,
        )
        result = evidence.validate_evidence(
            json.dumps(receipt).encode(),
            log,
            expected_head=HEAD,
            expected_configuration_scope=configuration,
            expected_native_field_scope=native,
        )
        self.assertEqual(result["configuration_fact_scope"], configuration)
        with self.assertRaisesRegex(ValueError, "receipt identity mismatch"):
            evidence.validate_evidence(
                json.dumps(receipt).encode(),
                log,
                expected_head=HEAD,
                expected_configuration_scope={"paths": ["views/b.xml"]},
                expected_native_field_scope=native,
            )

    def test_missing_duplicate_or_corrupt_alignment_markers_are_rejected(self):
        receipt, log = fixture()
        valid_receipt = json.loads(json.dumps(receipt))
        for label, mutated_log in (
            ("missing", log.replace(b"CONFIG_FACT_ALIGNMENT=", b"REMOVED=")),
            (
                "duplicate",
                log + b"CONFIG_FACT_ALIGNMENT={broken\n",
            ),
            (
                "corrupt",
                log.replace(
                    b'"result": "matched"',
                    b'"result": "matched",,',
                ),
            ),
        ):
            with self.subTest(label=label):
                current = copy.deepcopy(valid_receipt)
                current["log_sha256"] = hashlib.sha256(mutated_log).hexdigest()
                with self.assertRaisesRegex(
                    ValueError,
                    "alignment",
                ):
                    evidence.validate_evidence(
                        json.dumps(current).encode(),
                        mutated_log,
                        expected_head=HEAD,
                    )

    def test_scope_digest_cannot_disagree_with_scope_payload(self):
        receipt, log = fixture(
            configuration_scope={"paths": ["views/a.xml"]},
        )
        receipt["configuration_fact_scope"] = {"paths": ["views/b.xml"]}
        with self.assertRaisesRegex(ValueError, "receipt identity mismatch"):
            evidence.validate_evidence(
                json.dumps(receipt).encode(),
                log,
                expected_head=HEAD,
            )

    def test_wrong_method_count_database_and_head_are_rejected(self):
        receipt, log = fixture()
        mutations = (
            (
                "method",
                {"cases": ["wrong.case"], "execution_order": ["wrong.case"]},
                log,
            ),
            (
                "count",
                {
                    "count": 2,
                    "cases": ["wrong.case", "wrong.case"],
                },
                log,
            ),
            (
                "database",
                {"attempt_database": "sc_test_ffffffffffff_ffffffffffff"},
                log,
            ),
            ("head", {"head": "b" * 40}, log),
        )
        for label, changes, current_log in mutations:
            with self.subTest(label=label):
                current = copy.deepcopy(receipt)
                current.update(changes)
                current["log_sha256"] = hashlib.sha256(
                    current_log
                ).hexdigest()
                with self.assertRaises(ValueError):
                    evidence.validate_evidence(
                        json.dumps(current).encode(),
                        current_log,
                        expected_head=HEAD,
                    )

    def test_log_method_drift_is_rejected_even_when_receipt_is_rehashed(self):
        receipt, log = fixture()
        changed_log = log.replace(
            b"test_installed_database_facts_match_contract",
            b"test_wrong_method",
        )
        receipt["log_sha256"] = hashlib.sha256(changed_log).hexdigest()
        with self.assertRaisesRegex(ValueError, "method/count"):
            evidence.validate_evidence(
                json.dumps(receipt).encode(),
                changed_log,
                expected_head=HEAD,
            )

    def test_clean_candidate_is_required_for_ci_evidence(self):
        receipt, log = fixture()
        receipt["dirty"] = " M scripts/example.py\n"
        with self.assertRaisesRegex(ValueError, "not clean"):
            evidence.validate_evidence(
                json.dumps(receipt).encode(),
                log,
                expected_head=HEAD,
                require_clean_head=True,
            )

    def test_registered_make_entry_runs_strict_validation_wrapper(self):
        makefile = (ROOT / "make/ci.mk").read_text(encoding="utf-8")
        match = re.search(
            r"^verify\.product\.fact_closure\.orm:[^\n]*\n"
            r"((?:\t[^\n]*\n)+)",
            makefile,
            re.M,
        )
        self.assertIsNotNone(match)
        recipe = match.group(1)
        self.assertIn(
            "python3 scripts/ci/product_fact_closure_evidence.py run",
            recipe,
        )
        self.assertNotIn("local.test.test", recipe)


if __name__ == "__main__":
    unittest.main()
