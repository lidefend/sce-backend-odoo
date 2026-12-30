#!/usr/bin/env python3
from __future__ import annotations

import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock


SCRIPT = Path(__file__).with_name("production_candidate_manifest_sync.py")
SPEC = importlib.util.spec_from_file_location("production_candidate_manifest_sync", SCRIPT)
assert SPEC and SPEC.loader
sync = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(sync)


class CandidateManifestSyncTests(unittest.TestCase):
    def check_manifest_set(self, version):
        source_sha = "a" * 40
        digest = "sha256:" + "b" * 64
        repository = "ghcr.io/lidefend/sce-product"
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            image = {"source_sha": source_sha, "image_digest": digest, "product_version": version}
            release = {
                "source_sha": source_sha,
                "image_digest": digest,
                "release_version": version,
                "registry_repository": repository,
                "registry_refs": [f"{repository}@{digest}"] * 2,
            }
            (directory / "image-manifest.json").write_text(json.dumps(image))
            manifest = directory / "product-release-manifest.json"
            manifest.write_text(json.dumps(release))
            (directory / "product-release-manifest.sha256").write_text(
                f"{sync.sha256(manifest)}  product-release-manifest.json\n"
            )
            with mock.patch.object(sync, "SECURE_ROOT", directory):
                self.assertEqual(set(sync.validate(directory, source_sha, digest, version)), set(sync.FILES))
                for wrong_digest, wrong_version in ((digest, "7.8.8"), ("sha256:" + "c" * 64, version)):
                    with self.subTest(version=wrong_version, digest=wrong_digest), self.assertRaises(sync.SyncError):
                        sync.validate(directory, source_sha, wrong_digest, wrong_version)

    def test_rc_manifest_set_requires_exact_version_and_digest(self):
        self.check_manifest_set("7.8.9-rc.12")

    def test_stable_manifest_set_requires_exact_version_and_digest(self):
        self.check_manifest_set("7.8.9")

    def test_remote_contract_is_new_immutable_directory_only(self):
        source = sync.REMOTE_INSTALL
        self.assertIn('/opt/sce/candidates', source)
        self.assertIn('os.replace(staging, target)', source)
        self.assertIn('immutable target differs', source)
        self.assertNotIn('docker', source)
        self.assertNotIn('systemctl', source)
        self.assertNotIn('shutil.rmtree(target)', source)


if __name__ == "__main__":
    unittest.main()
