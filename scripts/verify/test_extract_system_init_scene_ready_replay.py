from __future__ import annotations

import base64
import json
import os
import tempfile
import unittest
import zlib
from pathlib import Path

from scripts.verify.extract_system_init_scene_ready_replay import extract


class TestExtractSystemInitSceneReadyReplay(unittest.TestCase):
    def test_runtime_replay_make_entry_passes_the_captured_receipt(self):
        makefile = (
            Path(__file__).resolve().parents[2] / "make" / "dev.mk"
        ).read_text(encoding="utf-8")
        target = makefile.split(
            "verify.system.init.scene_ready.runtime_replay:",
            1,
        )[1].split("\n\n", 1)[0]
        self.assertIn(
            "2>&1 | tee .runtime/system-init-scene-ready-replay/capture.log",
            target,
        )
        self.assertIn(
            "sed -n 's/^\\[local.test\\] receipt=//p'",
            target,
        )
        self.assertIn("test -f \"$$receipt\"", target)
        self.assertIn("--receipt \"$$receipt\"", target)
        self.assertIn("--expected-head \"$$(git rev-parse HEAD)\"", target)

    def test_extracts_latest_attempt_for_the_expected_head(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            runtime_root = root / "runtime"
            mismatch = runtime_root / "100"
            match = runtime_root / "200"
            mismatch.mkdir(parents=True)
            match.mkdir(parents=True)
            old_payload = {
                "schema": "system-init-scene-ready-runtime-replay/v1",
                "database": "sc_test_aaaaaaaaaaaa_old",
                "roles": [{"role_key": "old"}],
            }
            payload = {
                "schema": "system-init-scene-ready-runtime-replay/v1",
                "database": "sc_test_aaaaaaaaaaaa_bbbbbbbbbbbb",
                "roles": [{"role_key": "administrator"}],
            }
            for folder, module, current_payload, head in (
                (mismatch, "smart_construction_acceptance_fixture", old_payload, "b" * 40),
                (match, "smart_construction_acceptance_fixture", payload, "a" * 40),
            ):
                marker = base64.urlsafe_b64encode(
                    zlib.compress(json.dumps(current_payload).encode("utf-8"))
                ).decode("ascii")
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
                            "head": head,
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
            os.utime(mismatch / "receipt.json", (2_000_000_000, 2_000_000_000))
            os.utime(match / "receipt.json", (1_000_000_000, 1_000_000_000))
            output = root / "responses.json"
            result = extract(str(runtime_root), str(output), expected_head="a" * 40)
            self.assertEqual(result["roles"], payload["roles"])
            self.assertEqual(json.loads(output.read_text(encoding="utf-8")), payload)

    def test_explicit_receipt_is_the_authority(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            runtime_root = root / "runtime"
            first = runtime_root / "100"
            second = runtime_root / "200"
            first.mkdir(parents=True)
            second.mkdir(parents=True)
            payloads = {}
            for folder, role in ((first, "administrator"), (second, "other")):
                payload = {
                    "schema": "system-init-scene-ready-runtime-replay/v1",
                    "database": "sc_test_aaaaaaaaaaaa_bbbbbbbbbbbb",
                    "roles": [{"role_key": role}],
                }
                payloads[folder.name] = payload
                marker = base64.urlsafe_b64encode(
                    zlib.compress(json.dumps(payload).encode("utf-8"))
                ).decode("ascii")
                log = folder / "odoo.log"
                log.write_text(
                    "SYSTEM_INIT_SCENE_READY_REPLAY=" + marker + "\n",
                    encoding="utf-8",
                )
                (folder / "receipt.json").write_text(
                    json.dumps({
                        "module": "smart_construction_acceptance_fixture",
                        "status": "passed",
                        "head": "a" * 40,
                        "log": str(log),
                        "cases": [
                            "smart_construction_acceptance_fixture.tests."
                            "test_system_init_scene_ready_response_capture:"
                            "TestSystemInitSceneReadyResponseCapture."
                            "test_capture_declared_principals"
                        ],
                    }),
                    encoding="utf-8",
                )
            output = root / "responses.json"
            result = extract(
                str(runtime_root),
                str(output),
                receipt=str(first / "receipt.json"),
                expected_head="a" * 40,
            )
            self.assertEqual(result, payloads["100"])


if __name__ == "__main__":
    unittest.main()
