from __future__ import annotations

import copy
import hashlib
import json
import re
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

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
    mode="iteration",
):
    identity = evidence.identity()
    (
        configuration_scope,
        native_field_scope,
        scope_sha256,
    ) = evidence.scope_identity(
        configuration_scope,
        native_field_scope,
    )
    checks = (configuration_scope or {}).get("business_regressions", [])
    alignment = {
        "centers": 1,
        "database": DATABASE,
        "direct_menus": 1,
        "business_regressions": checks,
        "enterprise_settings_checks": {
            "blocking_policy": True,
            "default_business_scope": True,
            "default_scene_renderability": True,
            "enterprise_profile_maintenance": True,
            "enterprise_settings_entries": True,
            "no_employee_auto_create": True,
            "project_initiation_after_role_assignment": True,
            "request_reuse": True,
            "system_user_role_approval": True,
            "system_user_role_batch_limit": True,
            "system_user_role_creation": True,
            "system_user_role_import": True,
        } if mode == "release" or "enterprise" in checks else None,
        "installed_module": "smart_construction_core",
        "obligations": [
            "database_installation",
            "installed_facts_to_generated_contract",
        ],
        "published_snapshot_checked": published_snapshot_checked,
        "release_verification": mode,
        "result": "matched",
        "roles": 19,
        "scenario_entries": 1,
        "scenarios": 1,
        "scope_sha256": scope_sha256,
    }
    log = (
        f"2026-12-06 08:00:00,000 1 INFO {DATABASE} "
        "odoo.addons.smart_construction_core.tests."
        "test_scenario_direct_entry_initialization: Starting "
        "TestScenarioDirectInitialization."
        "test_installed_database_facts_match_contract ...\n"
        f"2026-12-06 08:00:01,000 1 INFO {DATABASE} "
        "odoo.tests.result: 0 failed, 0 error(s) of 1 tests "
        f"when loading database '{DATABASE}'\n"
        "CONFIG_FACT_ALIGNMENT="
        + json.dumps(alignment, sort_keys=True)
        + "\n"
    ).encode() + log_suffix
    if mode == "iteration":
        phases = []
        if checks:
            phases.append("business")
        if configuration_scope is not None and not configuration_scope.get("regression_only"):
            phases.append("configuration")
        if native_field_scope is not None:
            phases.append("fields")
        log = ("".join(f"FACT_WORK_BEGIN={phase}\nFACT_WORK_END={phase} sql=0 seconds=0.000\n"
                       for phase in phases)
               + f"INFO {DATABASE} odoo.service.server: 1 post-tests in 4.00s, 3333 queries\n").encode() + log
    receipt = {
        "attempt_database": DATABASE,
        "orm_metrics": evidence.local_test_runner.orm_execution_metrics(log.decode(), DATABASE),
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
        "template_module": identity["template_module"],
        "native_field_scope": native_field_scope,
        "process_status": 0,
        "profile_unchanged": True,
        "schema": "local-test-execution/v1",
        "scope_sha256": scope_sha256,
        "source_unchanged": True,
        "status": "passed",
        "tags": identity["tag"],
        "test_surface_unchanged": True,
        "guard_status": 0,
    }
    return receipt, log


class ProductFactClosureEvidenceTests(unittest.TestCase):
    def test_run_current_selects_template_upgrade_by_verification_layer(self):
        for mode, expected in (("iteration", "1"), ("release", "0")):
            with self.subTest(mode=mode):
                git_result = SimpleNamespace(
                    returncode=0,
                    stdout=HEAD + "\n",
                    stderr="",
                )
                make_result = SimpleNamespace(
                    returncode=1,
                    stdout="",
                    stderr="",
                )
                with (
                    patch.object(
                        evidence,
                        "identity",
                        return_value={
                            "module": "smart_construction_core",
                            "template_module": "smart_construction_scene",
                            "tag": "/smart_construction_core:TestScenario",
                        },
                    ),
                    patch.object(
                        evidence.local_test_runner,
                        "product_fact_release_mode",
                        return_value=mode,
                    ),
                    patch.object(
                        evidence.local_test_runner,
                        "normalized_test_scope",
                        side_effect=(None, None),
                    ),
                    patch.object(
                        evidence.subprocess,
                        "run",
                        side_effect=(git_result, make_result),
                    ) as run,
                ):
                    self.assertEqual(evidence.run_current(root=ROOT), 1)
                environment = run.call_args_list[1].kwargs["env"]
                self.assertEqual(
                    environment["LOCAL_TEST_TEMPLATE_UPGRADE"],
                    expected,
                )
                self.assertEqual(
                    environment["LOCAL_TEST_TEMPLATE_MODULE"],
                    "smart_construction_scene",
                )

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

    def test_nonzero_process_and_guard_status_are_rejected(self):
        receipt, log = fixture()
        for key, value in (("process_status", 1), ("guard_status", 5)):
            with self.subTest(key=key):
                current = copy.deepcopy(receipt)
                current[key] = value
                with self.assertRaisesRegex(
                    ValueError,
                    "exit status mismatch: " + key,
                ):
                    evidence.validate_evidence(
                        json.dumps(current).encode(),
                        log,
                        expected_head=HEAD,
                    )

    def test_test_start_result_and_alignment_bind_one_database(self):
        foreign = "sc_test_ffffffffffff_ffffffffffff"
        receipt, log = fixture()
        mutations = (
            (
                "start",
                log.replace(
                    b"INFO " + DATABASE.encode() + b" odoo.addons.",
                    b"INFO " + foreign.encode() + b" odoo.addons.",
                    1,
                ),
                "method/count",
            ),
            (
                "result",
                log.replace(
                    (
                        "when loading database '"
                        + DATABASE
                        + "'"
                    ).encode(),
                    (
                        "when loading database '"
                        + foreign
                        + "'"
                    ).encode(),
                    1,
                ),
                "result database",
            ),
            (
                "alignment",
                log.replace(
                    (
                        '"database": "' + DATABASE + '"'
                    ).encode(),
                    (
                        '"database": "' + foreign + '"'
                    ).encode(),
                    1,
                ),
                "alignment identity",
            ),
        )
        for label, mutated_log, message in mutations:
            with self.subTest(label=label):
                current = copy.deepcopy(receipt)
                current["log_sha256"] = hashlib.sha256(
                    mutated_log
                ).hexdigest()
                with self.assertRaisesRegex(ValueError, message):
                    evidence.validate_evidence(
                        json.dumps(current).encode(),
                        mutated_log,
                        expected_head=HEAD,
                    )

    def test_alignment_and_receipt_must_consume_the_same_scope(self):
        configuration = {"paths": ["views/a.xml"]}
        native = {"mapping_status": "ready"}
        receipt, log = fixture(
            configuration_scope=configuration,
            native_field_scope=native,
        )
        changed_log = log.replace(
            receipt["scope_sha256"].encode("utf-8"),
            b"0" * 64,
            1,
        )
        current = copy.deepcopy(receipt)
        current["log_sha256"] = hashlib.sha256(
            changed_log
        ).hexdigest()
        with self.assertRaisesRegex(
            ValueError,
            "alignment identity",
        ):
            evidence.validate_evidence(
                json.dumps(current).encode(),
                changed_log,
                expected_head=HEAD,
                expected_configuration_scope=configuration,
                expected_native_field_scope=native,
            )

        unscoped_receipt, unscoped_log = fixture()
        (
            scoped_configuration,
            scoped_native,
            scoped_digest,
        ) = evidence.scope_identity(configuration, native)
        scoped_receipt = copy.deepcopy(unscoped_receipt)
        scoped_receipt.update({
            "configuration_fact_scope": scoped_configuration,
            "native_field_scope": scoped_native,
            "scope_sha256": scoped_digest,
        })
        with self.assertRaisesRegex(
            ValueError,
            "alignment identity",
        ):
            evidence.validate_evidence(
                json.dumps(scoped_receipt).encode(),
                unscoped_log,
                expected_head=HEAD,
                expected_configuration_scope=configuration,
                expected_native_field_scope=native,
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

    def test_scene_environment_and_enterprise_settings_assertions_are_required(self):
        receipt, log = fixture()
        wrong_environment = copy.deepcopy(receipt)
        wrong_environment["template_module"] = "smart_construction_core"
        with self.assertRaisesRegex(
            ValueError,
            "receipt identity mismatch",
        ):
            evidence.validate_evidence(
                json.dumps(wrong_environment).encode(),
                log,
                expected_head=HEAD,
            )

        receipt, log = fixture(mode="release")
        evidence.validate_evidence(json.dumps(receipt).encode(), log, expected_head=HEAD,
                                   expected_release_mode="release")
        alignment = json.loads(
            log.split(b"CONFIG_FACT_ALIGNMENT=", 1)[1].splitlines()[0]
        )
        alignment["enterprise_settings_checks"].pop(
            "system_user_role_import"
        )
        changed_log = (
            log.split(b"CONFIG_FACT_ALIGNMENT=", 1)[0]
            + b"CONFIG_FACT_ALIGNMENT="
            + json.dumps(alignment, sort_keys=True).encode()
            + b"\n"
        )
        current = copy.deepcopy(receipt)
        current["log_sha256"] = hashlib.sha256(changed_log).hexdigest()
        with self.assertRaisesRegex(
            ValueError,
            "enterprise settings assertion evidence",
        ):
            evidence.validate_evidence(
                json.dumps(current).encode(),
                changed_log,
                expected_release_mode="release",
                expected_head=HEAD,
            )


    def test_fixed_iteration_cost(self):
        def check(sql, *, scope=None, segment=b"", extra=b"", seconds=4):
            receipt, log = fixture(configuration_scope=scope)
            log = log.replace(b"3333 queries", f"{sql} queries".encode())
            log = log.replace(b"in 4.00s", f"in {seconds}.00s".encode())
            if scope:
                log = log.split(b"seconds=0.000\n", 1)[1]
            log = segment + log + extra
            receipt["log_sha256"] = hashlib.sha256(log).hexdigest()
            receipt["orm_metrics"] = evidence.local_test_runner.orm_execution_metrics(log.decode(), DATABASE)
            return evidence.validate_evidence(json.dumps(receipt).encode(), log, expected_head=HEAD,
                                              expected_configuration_scope=scope)["iteration_cost"]

        # A series of individually small increases cannot silently reset the reference.
        for total in (3333, 3500, 3700, 3900, 4000):
            self.assertEqual(check(total)["fixed"]["sql"], total)
        with self.assertRaisesRegex(ValueError, "SQL=4001"):
            check(4001)
        with self.assertRaisesRegex(ValueError, "contracts=1"):
            check(3333, extra=b"contractSlo {}\n")
        self.assertEqual(check(3333, seconds=75)["fixed"]["seconds"], 75)
        scope = {"regression_only": True, "business_regressions": ["payment_amount", "payment_print"]}
        selected = (b"FACT_WORK_BEGIN=business\ncontractSlo {}\n"
                    b"The PDF report has been generated for model: payment.request\n"
                    b"FACT_WORK_END=business sql=30000 seconds=1.500\n")
        self.assertEqual(check(33333, scope=scope, segment=selected)["fixed"]["sql"], 3333)
        with self.assertRaisesRegex(ValueError, "SQL=4001"):
            check(34001, scope=scope, segment=selected)
        for segment in (b"", selected * 2, selected.replace(b"business", b"fields")):
            with self.assertRaisesRegex(ValueError, "boundaries"):
                check(33333, scope=scope, segment=segment)

    def test_unplanned_iteration_work(self):
        receipt, log = fixture()
        for marker in (b"The PDF report has been generated for model: payment.request",
                       b"done importing data into model: res.users",
                       b"contract_duties: AUTH-NAV-01C", b"contract_settlement_authority: AUTH-NAV-01B"):
            current = log + marker
            receipt["log_sha256"] = hashlib.sha256(current).hexdigest()
            with self.assertRaisesRegex(ValueError, "unplanned ORM work"):
                evidence.validate_evidence(json.dumps(receipt).encode(), current, expected_head=HEAD)
        for current in (log.replace(b"3333 queries", b"2 queries"), log.replace(b"post-tests", b"missing")):
            receipt["log_sha256"] = hashlib.sha256(current).hexdigest()
            with self.assertRaisesRegex(ValueError, "post-test counters"):
                evidence.validate_evidence(json.dumps(receipt).encode(), current, expected_head=HEAD)

    def test_iteration_rejects_missing_or_unplanned_business_work(self):
        for checks in ([], ["enterprise"], ["payment_amount"]):
            with self.subTest(checks=checks):
                scope = {"business_regressions": checks}
                receipt, log = fixture(configuration_scope=scope)
                def verify(log):
                    receipt["log_sha256"] = hashlib.sha256(log).hexdigest()
                    return evidence.validate_evidence(
                        json.dumps(receipt).encode(), log, expected_head=HEAD,
                        expected_configuration_scope=scope,
                    )
                result = verify(log)
                self.assertEqual(result["business_regressions"], checks)
                self.assertEqual(bool(result["enterprise_settings_checks"]), "enterprise" in checks)
                prefix, raw = log.split(b"CONFIG_FACT_ALIGNMENT=")
                row = json.loads(raw)
                if checks == ["enterprise"]:
                    row["enterprise_settings_checks"] = None
                else:
                    row["business_regressions"] = ["payment_print"]
                with self.assertRaisesRegex(ValueError, "enterprise settings|business regression"):
                    verify(prefix + b"CONFIG_FACT_ALIGNMENT=" + json.dumps(row).encode() + b"\n")


if __name__ == "__main__":
    unittest.main()
