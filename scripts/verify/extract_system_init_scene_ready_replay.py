#!/usr/bin/env python3
from __future__ import annotations

import argparse
import base64
import json
import re
import subprocess
import zlib
from pathlib import Path


MARKER = re.compile(r"SYSTEM_INIT_SCENE_READY_REPLAY=([A-Za-z0-9_=-]+)")


def _attempt_key(path: Path) -> tuple[int, str]:
    try:
        return (int(path.parent.name), path.as_posix())
    except ValueError:
        return (-1, path.as_posix())


def _current_head() -> str:
    result = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        capture_output=True,
        text=True,
        check=False,
    )
    return result.stdout.strip() if result.returncode == 0 else ""


def extract(
    runtime_root: str,
    output_path: str,
    *,
    receipt: str = "",
    expected_head: str = "",
) -> dict:
    receipts = []
    paths = [Path(receipt)] if receipt else list(Path(runtime_root).glob("*/receipt.json"))
    for path in paths:
        try:
            receipt_data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if expected_head and receipt_data.get("head") != expected_head:
            continue
        if (
            receipt_data.get("module") == "smart_construction_acceptance_fixture"
            and receipt_data.get("status") == "passed"
            and any(
                case.endswith(
                    "smart_construction_acceptance_fixture.tests.test_system_init_scene_ready_response_capture:"
                    "TestSystemInitSceneReadyResponseCapture.test_capture_declared_principals"
                )
                for case in receipt_data.get("cases") or []
            )
        ):
            receipts.append((_attempt_key(path), path, receipt_data))
    if not receipts:
        identity = f" head={expected_head}" if expected_head else ""
        raise SystemExit(f"matching system.init runtime capture receipt not found{identity}")
    _, receipt_path, receipt_data = max(receipts, key=lambda item: item[0])
    log_path = Path(receipt_data["log"])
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
    parser.add_argument("--receipt", default="")
    parser.add_argument("--expected-head", default="")
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    extract(
        args.runtime_root,
        args.output,
        receipt=args.receipt,
        expected_head=args.expected_head or _current_head(),
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
