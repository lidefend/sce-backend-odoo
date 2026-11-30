#!/usr/bin/env python3
from __future__ import annotations

import copy
import unittest

from scripts.verify import platform_namespace_enrollment_evidence as evidence


def payloads():
    readback = {
        "ok": True,
        "database_bound": True,
        "customer_business_data_allowed": False,
        "namespace": {
            "namespace_id": "ns_000000000101",
            "alias": "lifecycle-rehearsal",
            "alias_kind": "path",
            "audience": "tenant",
            "lifecycle_state": "active",
            "duty_key": "tenant_lifecycle_rehearsal",
            "tenant_key": "lifecycle-rehearsal-only",
        },
    }
    acceptance = {
        "ok": True,
        "operations": [{}, {}, {}, {}, {}],
        "namespace_operations": [
            {"operation": "register", "readback": {"lifecycle_state": "declared"}},
            {"operation": "activate", "readback": {"lifecycle_state": "active"}},
        ],
    }
    return readback, acceptance


class NamespaceEnrollmentEvidenceTests(unittest.TestCase):
    def test_current_shape_passes(self):
        result = evidence.validate_payloads(*payloads())
        self.assertEqual(result["lifecycle_state"], "active")

    def test_wrong_namespace_state_is_rejected(self):
        readback, acceptance = payloads()
        readback["namespace"]["lifecycle_state"] = "declared"
        with self.assertRaisesRegex(evidence.EnrollmentEvidenceError, "identity mismatch"):
            evidence.validate_payloads(readback, acceptance)

    def test_business_data_or_database_boundary_is_rejected(self):
        for key, value in (
            ("database_bound", False),
            ("customer_business_data_allowed", True),
        ):
            readback, acceptance = payloads()
            readback[key] = value
            with self.subTest(key=key), self.assertRaises(evidence.EnrollmentEvidenceError):
                evidence.validate_payloads(readback, acceptance)

    def test_missing_namespace_operations_are_rejected(self):
        readback, acceptance = payloads()
        acceptance["namespace_operations"].pop()
        with self.assertRaisesRegex(evidence.EnrollmentEvidenceError, "register/activate"):
            evidence.validate_payloads(readback, acceptance)


if __name__ == "__main__":
    unittest.main()
