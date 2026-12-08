from __future__ import annotations

import base64
import json
import tempfile
import unittest
import zlib
from pathlib import Path

from scripts.verify.extract_system_init_scene_ready_replay import extract


class TestExtractSystemInitSceneReadyReplay(unittest.TestCase):
    def test_extracts_latest_matching_receipt_marker(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            runtime_root = root / "runtime"
            mismatch = runtime_root / "old"
            match = runtime_root / "current"
            mismatch.mkdir(parents=True)
            match.mkdir(parents=True)
            payload = {
                "schema": "system-init-scene-ready-runtime-replay/v1",
                "database": "sc_test_aaaaaaaaaaaa_bbbbbbbbbbbb",
                "roles": [{"role_key": "administrator"}],
            }
            marker = base64.urlsafe_b64encode(
                zlib.compress(json.dumps(payload).encode("utf-8"))
            ).decode("ascii")
            for folder, module in (
                (mismatch, "wrong_module"),
                (match, "smart_construction_acceptance_fixture"),
            ):
                log = folder / "odoo.log"
                log.write_text(
                    "SYSTEM_INIT_SCENE_READY_REPLAY=" + marker + "\n",
                    encoding="utf-8",
                )
                (folder / "receipt.json").write_text(
                    json.dumps(
                        {
                            "module": module,
                            "status": "passed",
                            "log": str(log),
                            "cases": [
                                "smart_construction_acceptance_fixture.tests."
                                "test_system_init_scene_ready_response_capture:"
                                "TestSystemInitSceneReadyResponseCapture."
                                "test_capture_declared_principals"
                            ],
                        }
                    ),
                    encoding="utf-8",
                )
            output = root / "responses.json"
            result = extract(str(runtime_root), str(output))
            self.assertEqual(result["roles"], payload["roles"])
            self.assertEqual(json.loads(output.read_text(encoding="utf-8")), payload)


if __name__ == "__main__":
    unittest.main()
