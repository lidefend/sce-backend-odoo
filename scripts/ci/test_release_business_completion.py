import json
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
            "attempt_database": "sc_test_0123456789ab_0123456789ab",
        }
        receipt_bytes = json.dumps(receipt, indent=2, sort_keys=True).encode() + b"\n"
        log_bytes = b"exact release business completion execution\n"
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
        }
        self.assertEqual(
            completion._receipt(receipt, contract["module"], selectors).name,
            "release-business-completion.log",
        )


if __name__ == "__main__":
    unittest.main()
