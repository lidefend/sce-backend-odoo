#!/usr/bin/env python3
"""Materialize the private exact-identity profile for disposable CI tests."""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.dev.local_test_runner import PROFILE_IDENTITY


SECRETS = ("DB_PASSWORD", "ADMIN_PASSWD", "JWT_SECRET")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    runner_temp = Path(os.environ.get("RUNNER_TEMP", "")).resolve()
    output = args.output
    if (
        os.environ.get("GITHUB_ACTIONS") != "true"
        or os.environ.get("GITHUB_REPOSITORY") != "lidefend/sce-backend-odoo"
        or not runner_temp.is_dir()
        or output.parent.resolve() != runner_temp
        or output.name != "local-test-profile.env"
        or output.is_symlink()
    ):
        raise SystemExit("local.test profile output is outside the governed CI identity")
    values = dict(PROFILE_IDENTITY)
    values["SC_ENVIRONMENT"] = "test"
    for key in SECRETS:
        value = os.environ.get(key, "")
        if not value or "\n" in value or "\r" in value:
            raise SystemExit(f"missing or invalid CI test secret: {key}")
        values[key] = value
    umask = os.umask(0o077)
    try:
        output.write_text(
            "".join(f"{key}={value}\n" for key, value in values.items()),
            encoding="utf-8",
        )
    finally:
        os.umask(umask)
    output.chmod(0o600)
    print("[local.test.profile] PASS private exact-identity profile prepared")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
