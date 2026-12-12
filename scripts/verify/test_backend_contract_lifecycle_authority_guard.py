from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.verify import backend_contract_lifecycle_authority_guard as guard


AUTHORITY = 'stage="runtime_delivery"\ntrace_id=trace_id\n'


UNIFIED_HANDLER = """
    def _handle_contract(self, params, *, scene_native_request=False):
        contract_v2 = _authority.seal_runtime_contract(
            self,
            contract_v2,
        )
        contract_v2 = trim_unified_page_contract_v2(
            contract_v2,
        )
        contract_v2 = _authority.seal_runtime_contract(
            self,
            contract_v2,
        )
        return contract_v2

    def _handle_scene_contract(self, params, *, client_type, delivery_profile):
        native_params = dict(params)
        return self._handle_contract(native_params, scene_native_request=True)
"""


DUPLICATE_SCENE_TRIM = """
    def _handle_contract(self, params, *, scene_native_request=False):
        contract_v2 = _authority.seal_runtime_contract(self, contract_v2)
        contract_v2 = trim_unified_page_contract_v2(contract_v2)
        contract_v2 = _authority.seal_runtime_contract(self, contract_v2)
        return contract_v2

    def _handle_scene_contract(self, params, *, client_type, delivery_profile):
        contract_v2 = trim_unified_page_contract_v2(contract_v2)
        return _authority.seal_runtime_contract(self, contract_v2)
"""


class RuntimeContractAuthorityTests(unittest.TestCase):
    def check(self, handler_text: str) -> dict:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            handler = root / "ui_contract_v2.py"
            authority = root / "ui_contract_v2_authority.py"
            handler.write_text(handler_text, encoding="utf-8")
            authority.write_text(AUTHORITY, encoding="utf-8")
            with (
                patch.object(guard, "HANDLER_PATH", handler),
                patch.object(guard, "HANDLER_AUTHORITY_PATH", authority),
            ):
                return guard.check_runtime()

    def test_scene_delivery_uses_shared_native_trim_and_reseal(self):
        self.assertEqual(
            self.check(UNIFIED_HANDLER),
            {
                "trimPaths": 1,
                "resealPaths": 2,
                "sceneDelegatesToNative": True,
            },
        )

    def test_duplicate_scene_trim_path_is_rejected(self):
        with self.assertRaisesRegex(AssertionError, "one trim path"):
            self.check(DUPLICATE_SCENE_TRIM)

    def test_scene_allows_recording_timings_before_returning_the_native_result(self):
        handler = UNIFIED_HANDLER.replace(
            "return self._handle_contract(native_params, scene_native_request=True)",
            "result = self._handle_contract(native_params, scene_native_request=True)\n"
            "        result.meta['scene_entry_timing_ms'] = {}\n"
            "        return result",
        )
        self.assertTrue(self.check(handler)["sceneDelegatesToNative"])

    def test_scene_must_return_the_native_result(self):
        handler = UNIFIED_HANDLER.replace(
            "return self._handle_contract(native_params, scene_native_request=True)",
            "result = self._handle_contract(native_params, scene_native_request=True)\n"
            "        result = params\n"
            "        return result",
        )
        with self.assertRaisesRegex(AssertionError, "must return the native result"):
            self.check(handler)


if __name__ == "__main__":
    unittest.main()
