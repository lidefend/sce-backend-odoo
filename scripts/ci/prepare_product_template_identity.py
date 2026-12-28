#!/usr/bin/env python3
"""Bind one worker's built installation runtime to the portable ORM cache key."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.dev import local_test_runner as runner
from scripts.dev import product_test_template_archive as archive


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--profile", required=True, type=Path)
    parser.add_argument("--odoo-image", required=True)
    parser.add_argument("--postgres-image", required=True)
    parser.add_argument("--odoo-base-image", required=True)
    args = parser.parse_args()

    directory = archive.archive_directory()
    if directory is None or not re.fullmatch(r"[^@\s]+@sha256:[0-9a-f]{64}", args.odoo_base_image):
        raise SystemExit("Expected a governed runner and digest-pinned Odoo base image.")
    profile = runner.profile(args.profile)
    image_id, postgres_id = [
        subprocess.check_output(["docker", "image", "inspect", image, "--format", "{{.Id}}"],
                                text=True, timeout=30).strip()
        for image in (args.odoo_image, args.postgres_image)
    ]
    sources = runner.product_template_installation_sources(
        os.environ.copy(), runner.installation_test_directories(),
    )
    runtime = archive.odoo_runtime_fingerprint(image_id)
    key = archive.archive_identity(
        schema=sources, odoo_runtime=runtime, postgres_image=postgres_id, base_image=args.odoo_base_image,
        profile=profile, template_module="smart_construction_scene",
    )
    manifest = directory.parent / archive.INSTALL_IDENTITY_NAME
    if manifest.is_symlink():
        raise SystemExit("Installation identity must be a worker-local file.")
    manifest.write_text(json.dumps({
        "version": archive.ARCHIVE_VERSION, "odoo_image_id": image_id, "postgres_image_id": postgres_id,
        "base_image": args.odoo_base_image, "source_sha256": sources, "runtime_sha256": runtime,
    }) + "\n")
    print(f"key=sce-product-fact-template-v{archive.ARCHIVE_VERSION}-{key}")


if __name__ == "__main__":
    main()
