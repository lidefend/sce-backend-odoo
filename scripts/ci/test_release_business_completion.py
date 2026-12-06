import json
import hashlib
import unittest

from scripts.ci import release_business_completion as completion


class ReleaseBusinessCompletionTests(unittest.TestCase):
    def test_contract_binds_exact_tests_to_real_assertions(self):
        contract = completion.load_contract()
        self.assertEqual(contract["module"], "smart_construction_core")
        self.assertGreaterEqual(contract["minimum_test_count"], len(contract["selectors"]))
        self.assertEqual(
            {row["id"] for row in contract["obligations"]},
            {
                "project_contract_approval_execution_readback",
                "approval_denial_and_required_reason",
                "cross_company_payment_isolation",
            },
        )

    def test_artifact_verification_requires_exact_receipt_and_log_bytes(self):
        contract = completion.load_contract()
        head, tree = "a" * 40, "b" * 40
        cases = [
            "smart_construction_core.tests.test_approval_contract_closure:"
            "TestApprovalContractClosure.test_general_contract_task_drives_page_and_execution_without_general_write",
            "smart_construction_core.tests.test_approval_contract_closure:"
            "TestApprovalContractClosure.test_payment_request_control_uses_the_same_contract_and_execution_boundary",
            "smart_construction_core.tests.test_approval_contract_closure:"
            "TestApprovalContractClosure.test_payment_reject_consumes_the_declared_reason_before_and_at_execution",
            "smart_construction_core.tests.test_um_p3_payment_ledger_request_permission_orm:"
            "TestUmP3PaymentLedgerRequestPermissionOrm.test_a_b_and_multi_company_search_and_count",
        ]
        database = "sc_test_0123456789ab_0123456789ab"
        log_lines = [
            "2026-12-06 08:00:00,000 1 INFO "
            f"{database} odoo.addons.{case.split(':', 1)[0]}: "
            f"Starting {case.split(':', 1)[1]} ..."
            for case in cases
        ]
        log_lines.extend([
            "2026-12-06 08:00:01,000 1 INFO "
            f"{database} odoo.tests.result: 0 failed, 0 error(s) of 4 tests",
        ])
        log_bytes = ("\n".join(log_lines) + "\n").encode()
        receipt = {
            "schema": "local-test-execution/v1",
            "status": "passed",
            "head": head,
            "module": contract["module"],
            "tags": ",".join(row["selector"] for row in contract["selectors"]),
            "source_unchanged": True,
            "test_surface_unchanged": True,
            "profile_unchanged": True,
            "image_unchanged": True,
            "cleanup": "removed_exact_carrier",
            "dirty": "",
            "count": len(cases),
            "cases": cases,
            "attempt_database": database,
            "log_sha256": hashlib.sha256(log_bytes).hexdigest(),
        }
        receipt_bytes = json.dumps(receipt, indent=2, sort_keys=True).encode() + b"\n"
        summary = {
            "schema_version": completion.SCHEMA,
            "contract_id": contract["id"],
            "result": "PASS",
            "head": head,
            "tree": tree,
            "count": len(cases),
            "cases": cases,
            "selectors": [row["selector"] for row in contract["selectors"]],
            "obligations": contract["obligations"],
            "receipt_sha256": completion._sha256(receipt_bytes),
            "execution_log_sha256": completion._sha256(log_bytes),
        }
        members = {
            "release-business-completion.json": json.dumps(summary).encode(),
            "local-test-receipt.json": receipt_bytes,
            "execution.log": log_bytes,
        }
        verified = completion.verify_artifacts(
            members,
            head=head,
            tree=tree,
            minimum_test_count=contract["minimum_test_count"],
        )
        self.assertEqual(verified["status"], "VERIFIED")
        forged = dict(members)
        forged["execution.log"] = (
            log_bytes
            + (
                "2026-12-06 08:00:02,000 1 INFO "
                f"{database} odoo.tests.result: 1 failed, 0 error(s) of 4 tests\n"
            ).encode()
        )
        forged_summary = dict(summary)
        forged_summary["execution_log_sha256"] = completion._sha256(
            forged["execution.log"]
        )
        forged["release-business-completion.json"] = (
            json.dumps(forged_summary, indent=2, sort_keys=True) + "\n"
        ).encode()
        with self.assertRaisesRegex(
            completion.BusinessCompletionError,
            "receipt log hash mismatch",
        ):
            completion.verify_artifacts(
                forged,
                head=head,
                tree=tree,
                minimum_test_count=contract["minimum_test_count"],
            )
        wrong_count = dict(summary)
        wrong_count["count"] = len(cases) + 1
        count_members = dict(members)
        count_members["release-business-completion.json"] = (
            json.dumps(wrong_count, indent=2, sort_keys=True) + "\n"
        ).encode()
        with self.assertRaisesRegex(
            completion.BusinessCompletionError,
            "receipt cases mismatch",
        ):
            completion.verify_artifacts(
                count_members,
                head=head,
                tree=tree,
                minimum_test_count=contract["minimum_test_count"],
            )
        foreign_database = dict(receipt)
        foreign_database["attempt_database"] = (
            "sc_test_ffffffffffff_ffffffffffff"
        )
        foreign_database_bytes = (
            json.dumps(foreign_database, indent=2, sort_keys=True) + "\n"
        ).encode()
        foreign_summary = dict(summary)
        foreign_summary["receipt_sha256"] = completion._sha256(
            foreign_database_bytes
        )
        foreign_members = {
            **members,
            "local-test-receipt.json": foreign_database_bytes,
            "release-business-completion.json": (
                json.dumps(foreign_summary, indent=2, sort_keys=True) + "\n"
            ).encode(),
        }
        with self.assertRaisesRegex(
            completion.BusinessCompletionError,
            "identity mismatch",
        ):
            completion.verify_artifacts(
                foreign_members,
                head=head,
                tree=tree,
                minimum_test_count=contract["minimum_test_count"],
            )
        members["execution.log"] = b"changed\n"
        with self.assertRaisesRegex(
            completion.BusinessCompletionError,
            "summary identity mismatch",
        ):
            completion.verify_artifacts(
                members,
                head=head,
                tree=tree,
                minimum_test_count=contract["minimum_test_count"],
            )

    def test_receipt_selector_identity_uses_odoo_module_separator(self):
        contract = completion.load_contract()
        selectors = [row["selector"] for row in contract["selectors"]]
        cases = [
            selector.split(":", 1)[1].replace("/", ".")
            for selector in selectors
        ]
        cases = [
            "smart_construction_core.tests.test_example:" + case
            for case in cases
        ]
        receipt = {
            "schema": "local-test-execution/v1",
            "status": "passed",
            "module": contract["module"],
            "source_unchanged": True,
            "test_surface_unchanged": True,
            "profile_unchanged": True,
            "image_unchanged": True,
            "cleanup": "removed_exact_carrier",
            "dirty": "",
            "count": len(cases),
            "cases": cases,
            "log": "/tmp/release-business-completion.log",
            "attempt_database": "sc_test_0123456789ab_0123456789ab",
        }
        self.assertEqual(
            completion._receipt(receipt, contract["module"], selectors).name,
            "release-business-completion.log",
        )

    def test_log_parser_rejects_missing_failed_and_foreign_execution(self):
        database = "sc_test_0123456789ab_0123456789ab"
        module = "smart_construction_core"
        case = (
            "smart_construction_core.tests.test_approval_contract_closure:"
            "TestApprovalContractClosure.test_payment_request_control_uses_the_same_contract_and_execution_boundary"
        )
        logger, test_identity = case.split(":", 1)
        clean = (
            f"2026-12-06 08:00:00,000 1 INFO {database} "
            f"odoo.addons.{logger}: Starting {test_identity} ...\n"
            f"2026-12-06 08:00:01,000 1 INFO {database} odoo.tests.result: "
            "0 failed, 0 error(s) of 1 tests\n"
        ).encode()
        self.assertEqual(
            completion._log_cases(clean, module, database),
            [
                case
            ],
        )
        with self.assertRaisesRegex(
            completion.BusinessCompletionError,
            "contains a failure",
        ):
            completion._log_cases(clean + b"FAIL: requested\n", module, database)
        with self.assertRaisesRegex(
            completion.BusinessCompletionError,
            "identity mismatch",
        ):
            completion._log_cases(clean, module, "sc_test_ffffffffffff_ffffffffffff")
        with self.assertRaisesRegex(
            completion.BusinessCompletionError,
            "no clean result",
        ):
            completion._log_cases(
                clean.replace(b"0 failed, 0 error", b"1 failed, 0 error"),
                module,
                database,
            )


if __name__ == "__main__":
    unittest.main()
