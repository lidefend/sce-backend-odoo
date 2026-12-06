#!/usr/bin/env python3
"""Load the single repository-owned logic validation baseline."""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_PATH = ROOT / "config/ci/owned_logic_validation_baseline_v1.json"
SCHEMA = "owned-logic-validation-baseline/v1"
TARGET = re.compile(r"^verify\.[A-Za-z0-9_.-]+$")
CHANNELS = ("backend", "frontend", "tooling")


class BaselineError(ValueError):
    pass


def load_baseline(path: Path = DEFAULT_PATH) -> dict:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if payload.get("schema_version") != SCHEMA or not payload.get("id"):
        raise BaselineError("owned-logic validation baseline identity is invalid")
    channels = payload.get("channels")
    if not isinstance(channels, dict) or set(channels) != set(CHANNELS):
        raise BaselineError("owned-logic validation channels must be closed")
    seen: set[str] = set()
    for channel in CHANNELS:
        targets = channels[channel]
        if not isinstance(targets, list) or not targets:
            raise BaselineError(f"owned-logic channel has no targets: {channel}")
        for target in targets:
            if not isinstance(target, str) or not TARGET.fullmatch(target):
                raise BaselineError(f"invalid owned-logic target: {target!r}")
            if target in seen:
                raise BaselineError(f"duplicate owned-logic target: {target}")
            seen.add(target)
    return payload


def baseline_targets(channel: str | None = None, *, path: Path = DEFAULT_PATH) -> list[str]:
    payload = load_baseline(path)
    if channel is None:
        channels = CHANNELS
    elif channel in CHANNELS:
        channels = (channel,)
    else:
        raise BaselineError(f"unsupported owned-logic channel: {channel}")
    return sorted({
        target
        for name in channels
        for target in payload["channels"][name]
    })


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--channel", choices=CHANNELS)
    parser.add_argument("--github-output")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    targets = baseline_targets(args.channel)
    payload = load_baseline()
    result = {
        "schema_version": payload["schema_version"],
        "baseline_id": payload["id"],
        "channel": args.channel or "all",
        "targets": targets,
    }
    rendered = json.dumps(result, indent=2, sort_keys=True) + "\n"
    if args.github_output:
        flat = json.dumps(targets, separators=(",", ":"))
        with Path(args.github_output).open("a", encoding="utf-8") as handle:
            handle.write(f"owned_logic_targets_json={flat}\n")
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered, encoding="utf-8")
    print(rendered, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
