from __future__ import annotations

import contextlib
import io
import unittest

from scripts.verify import unified_page_contract_v2_guard_inventory as inventory


class UnifiedPageContractV2GuardInventoryTest(unittest.TestCase):
    def test_current_inventory_passes(self) -> None:
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            self.assertEqual(inventory.main(), 0)
        self.assertIn("[unified_page_contract_v2_guard_inventory] PASS", output.getvalue())

    def test_shared_source_evidence_is_bound_to_its_consumers(self) -> None:
        self.assertIn(
            "scripts/verify/typescript_source_evidence.py",
            inventory.OFFLINE_TARGETS["verify.unified_page_contract.v2.assembler"],
        )
        self.assertIn(
            "scripts/verify/typescript_source_evidence.py",
            inventory.OFFLINE_TARGETS["verify.unified_page_contract.v2.web_consumer"],
        )


if __name__ == "__main__":
    unittest.main()
