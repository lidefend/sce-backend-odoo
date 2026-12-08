#!/usr/bin/env python3
from __future__ import annotations

import argparse
import base64
import json
import re
import zlib
from pathlib import Path


MARKER = re.compile(r"SYSTEM_INIT_SCENE_READY_REPLAY=([A-Za-z0-9_=-]+)")


def extract(runtime_root: str, output_path: str) -> dict:
    receipts = []
    for path in Path(runtime_root).glob("*/receipt.json"):
        try:
            receipt = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if (
            receipt.get("module") == "smart_construction_acceptance_fixture"
            and receipt.get("status") == "passed"
            and any(
                case.endswith(
                    "smart_construction_acceptance_fixture.tests.test_system_init_scene_ready_response_capture:"
                    "TestSystemInitSceneReadyResponseCapture.test_capture_declared_principals"
                )
                for case in receipt.get("cases") or []
            )
        ):
            receipts.append((path.stat().st_mtime_ns, path, receipt))
    if not receipts:
        raise SystemExit("matching system.init runtime capture receipt not found")
    _, receipt_path, receipt = max(receipts)
    log_path = Path(receipt["log"])
    match = MARKER.search(log_path.read_text(encoding="utf-8"))
    if not match:
        raise SystemExit("system.init runtime capture marker not found")
    payload = json.loads(
        zlib.decompress(base64.urlsafe_b64decode(match.group(1))).decode("utf-8")
    )
    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(
        f"[system_init_scene_ready_replay] extracted receipt={receipt_path} "
        f"roles={len(payload.get('roles') or [])} output={output}"
    )
    return payload


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--runtime-root", default=".runtime/test-baseline")
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    extract(args.runtime_root, args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
