#!/usr/bin/env python3
"""Run one ci.local.iteration invocation and record its full wall-clock lane time.

This wrapper is observational only.  It streams the child output unchanged,
returns the child's exit code, and records lane telemetry on a best-effort basis
after the process ends.  A telemetry failure never changes the validation result.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import signal
import subprocess
import sys
import time
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.ci import lane_telemetry  # noqa: E402


LANE = "local.iteration"
DEFAULT_ENTRYPOINT = "ci.local.iteration"
OUTPUT_TAIL_BYTES = 1024 * 1024
RECEIPT_PATTERN = re.compile(r"\breceipt=([^\s]+)")
RECEIPT_LIMIT_BYTES = 5 * 1024 * 1024
FAILURE_OWNERS = set(lane_telemetry.FAILURE_OWNERS)


def _receipt_path(root: Path, output: str) -> Path | None:
    for raw in reversed(RECEIPT_PATTERN.findall(output)):
        candidate = Path(raw)
        if not candidate.is_absolute():
            candidate = root / candidate
        try:
            resolved = candidate.resolve(strict=False)
            relative = resolved.relative_to(
                (root / ".runtime/frontend-dev-validation/executions").resolve()
            )
        except (OSError, ValueError):
            continue
        if len(relative.parts) != 2 or relative.parts[1] != "receipt.json":
            continue
        if not resolved.is_file():
            continue
        if resolved.stat().st_size > RECEIPT_LIMIT_BYTES:
            return None
        return resolved
    return None


def _load_receipt(path: Path | None) -> dict | None:
    if path is None:
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return None
    return payload if isinstance(payload, dict) else None


def _owner_from_receipt(root: Path, output: str) -> tuple[str | None, Path | None, dict | None]:
    receipt = _receipt_path(root, output)
    if receipt is None:
        return None, None, None
    payload = _load_receipt(receipt)
    if payload is None:
        return None, receipt, None
    delivery = (
        payload.get("deliveryCost")
        if isinstance(payload.get("deliveryCost"), dict)
        else {}
    )
    owner = delivery.get("failureOwner")
    return owner if owner in FAILURE_OWNERS else None, receipt, payload


def failure_owner(root: Path, output: str, returncode: int) -> tuple[str, Path | None, dict | None]:
    owner, receipt, payload = _owner_from_receipt(root, output)
    if owner is not None:
        return owner, receipt, payload
    lowered = output.lower()
    if "[local.incremental] blocked" in lowered:
        if any(token in lowered for token in ("environment", "toolchain", "lock", "concurrent")):
            return "environment_defect", receipt, payload
        if any(token in lowered for token in ("evidence", "receipt")):
            return "baseline_evidence_defect", receipt, payload
        return "validation_tool_defect", receipt, payload
    if returncode in (126, 127):
        return "environment_defect", receipt, payload
    return "validation_tool_defect", receipt, payload


def _timing(payload: dict | None, lane_seconds: float) -> dict | None:
    if payload is None:
        return None
    delivery = payload.get("deliveryCost")
    if not isinstance(delivery, dict):
        return None
    executor_seconds = delivery.get("wallSeconds")
    target_execution = delivery.get("targetExecution")
    interval_union = (
        target_execution.get("intervalUnionSeconds")
        if isinstance(target_execution, dict)
        else None
    )
    if (
        isinstance(executor_seconds, bool)
        or not isinstance(executor_seconds, (int, float))
        or isinstance(interval_union, bool)
        or not isinstance(interval_union, (int, float))
    ):
        return None
    return {
        "incremental_executor_seconds": round(float(executor_seconds), 3),
        "outside_incremental_executor_seconds": round(
            max(lane_seconds - float(executor_seconds), 0.0),
            3,
        ),
        "target_interval_union_seconds": round(float(interval_union), 3),
    }


def run(
    root: Path,
    command: list[str],
    *,
    entrypoint: str = DEFAULT_ENTRYPOINT,
    output_stream=None,
) -> int:
    root = Path(root).resolve()
    output_stream = output_stream or sys.stdout
    started_monotonic = time.monotonic()
    started_epoch = time.time()
    environment = dict(
        os.environ,
        SC_LOCAL_ITERATION_STARTED_AT_EPOCH=f"{started_epoch:.6f}",
    )
    captured: list[str] = []
    try:
        process = subprocess.Popen(
            command,
            cwd=root,
            env=environment,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
        )
        assert process.stdout is not None
        tail = ""
        for line in process.stdout:
            print(line, end="", file=output_stream, flush=True)
            tail = (tail + line)[-OUTPUT_TAIL_BYTES:]
        process.stdout.close()
        returncode = process.wait()
        captured.append(tail)
    except OSError as exc:
        print(f"[local.iteration.lane] blocked: {exc}", file=output_stream, flush=True)
        returncode = 127
        captured.append(str(exc))

    duration = max(time.monotonic() - started_monotonic, 0.0)
    if returncode == 0:
        status = "passed"
        owner = None
        receipt = _receipt_path(root, "".join(captured))
        receipt_payload = _load_receipt(receipt)
    elif returncode in (130, -signal.SIGINT):
        status = "cancelled"
        owner = None
        receipt = _receipt_path(root, "".join(captured))
        receipt_payload = _load_receipt(receipt)
    else:
        status = "failed"
        owner, receipt, receipt_payload = failure_owner(
            root,
            "".join(captured),
            returncode,
        )
    if receipt is not None:
        print(
            f"[local.iteration.lane] linked_receipt="
            f"{receipt.relative_to(root).as_posix()}",
            file=output_stream,
            flush=True,
        )
    try:
        lane_telemetry.record(
            root,
            LANE,
            entrypoint,
            status,
            duration,
            failure_owner=owner,
            receipt=(
                receipt.relative_to(root).as_posix()
                if receipt is not None
                else None
            ),
            timing=_timing(receipt_payload, duration),
        )
    except Exception as exc:  # observability must never change validation outcome
        print(
            f"[local.iteration.lane] WARN telemetry not recorded: {exc}",
            file=output_stream,
            flush=True,
        )
    return returncode


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("entrypoint")
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)
    command = args.command
    if command and command[0] == "--":
        command = command[1:]
    if not command:
        parser.error("a child command is required after --")
    return run(ROOT, command, entrypoint=args.entrypoint)


if __name__ == "__main__":
    raise SystemExit(main())
