#!/usr/bin/env python3
from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock


SCRIPT = Path(__file__).with_name("production_release_config_promote.py")
SPEC = importlib.util.spec_from_file_location("production_release_config_promote", SCRIPT)
assert SPEC and SPEC.loader
promote = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(promote)


class ProductionReleaseConfigPromoteTests(unittest.TestCase):
    def test_promotion_keeps_exact_version_and_digest_inputs(self):
        args = SimpleNamespace(
            expected_live_main_sha="a" * 40, current_source_sha="b" * 40,
            next_source_sha="c" * 40, current_image_digest="sha256:" + "d" * 64,
            next_image_digest="sha256:" + "e" * 64, next_image_id="sha256:" + "f" * 64,
            acceptance_package_digest="1" * 64,
        )
        environment = {
            "ENV": "prod", "PROD_DANGER": "1",
            "CONFIRM_PRODUCTION_RELEASE_CONFIG_PROMOTE": promote.CONFIRMATION,
        }
        with mock.patch.dict(promote.os.environ, environment), mock.patch.object(promote, "preflight"):
            for version in ("2.0.0", "2.0.0-rc.2", "2.0.0-beta.1"):
                args.version = version
                with self.subTest(version=version), mock.patch.object(
                    promote, "run", return_value='{"status":"PASS","source_sha":"' + args.next_source_sha + '"}'
                ) as run:
                    if version.endswith("beta.1"):
                        with self.assertRaises(promote.PromoteError):
                            promote.promote(args)
                        run.assert_not_called()
                        continue
                    self.assertEqual(promote.promote(args)["status"], "PASS")
                    remote_args = run.call_args.args[0][-1]
                    self.assertIn(version, remote_args)
                    self.assertIn(args.next_image_digest, remote_args)

    def test_remote_contract_is_fixed_scope_atomic_and_rollback_capable(self):
        source = promote.REMOTE_PROMOTE
        self.assertIn('/opt/sce/config/sc_production/runtime.env', source)
        self.assertIn('/etc/scems/production-promotion.env', source)
        self.assertIn('sc_production-odoo-1', source)
        self.assertIn('sc_production-nginx-1', source)
        self.assertIn('shutil.copy2(runtime_backup, runtime_path)', source)
        self.assertIn('os.replace(runtime_temp, runtime_path)', source)
        self.assertIn('"ACCEPTANCE_PACKAGE_DIGEST": acceptance_digest', source)
        self.assertIn('observed_promotion.get("ACCEPTANCE_PACKAGE_DIGEST") != acceptance_digest', source)
        self.assertNotIn('systemctl', source)
        self.assertNotIn('docker compose', source)
        self.assertNotIn('DB_PASSWORD', source)

    def test_remote_contract_writes_and_reads_back_two_independent_image_identities(self):
        source = promote.REMOTE_PROMOTE
        for expected in (
            '"ODOO_IMAGE_REF": image_ref',
            '"EXPECTED_IMAGE_DIGEST": next_digest',
            '"FRONTEND_IMAGE_REF": frontend_ref',
            '"EXPECTED_FRONTEND_IMAGE_DIGEST": frontend_image_digest',
            '"FRONTEND_BUILD_SHA256": frontend_build_sha256',
            'observed_runtime.get("ODOO_IMAGE_REF") != image_ref',
            'observed_runtime.get("EXPECTED_IMAGE_DIGEST") != next_digest',
            'observed_runtime.get("FRONTEND_IMAGE_REF") != frontend_ref',
            'observed_runtime.get("EXPECTED_FRONTEND_IMAGE_DIGEST") != frontend_image_digest',
            'observed_runtime.get("FRONTEND_BUILD_SHA256") != frontend_build_sha256',
        ):
            with self.subTest(expected=expected):
                self.assertIn(expected, source)
        self.assertIn(
            'for key in ("FRONTEND_BUILD_SHA256", "EXPECTED_FRONTEND_IMAGE_DIGEST", '
            '"FRONTEND_IMAGE_REF", "NGINX_IMAGE_REF"):',
            source,
        )
        self.assertIn('runtime_rows.append(key + "=")', source)

    def test_remote_contract_derives_frontend_identity_from_its_own_registry_digest(self):
        source = promote.REMOTE_PROMOTE
        for expected in (
            'frontend_repository = str(image.get("frontend_registry_repository") or "").strip()',
            'frontend_ref = frontend_repository + "@" + frontend_image_digest',
            'frontend_tag != frontend_tags[0]',
            'image.get("frontend_registry_refs") != [frontend_ref, frontend_ref]',
            'image.get("registry_refs") != [image_ref, image_ref]',
            'release.get("frontend_image") != frontend_tag',
            'release.get("frontend_image_digest") != frontend_image_digest',
            'release.get("frontend_registry_refs") != [frontend_ref, frontend_ref]',
            'release.get("frontend_local_image_id") != frontend_image_id',
            'release.get("frontend_sha256") != frontend_build_sha256',
        ):
            with self.subTest(expected=expected):
                self.assertIn(expected, source)
        self.assertIn('ghcr.io/lidefend/sce-frontend', source)
        self.assertNotIn('release.get("image")', source)

    def test_remote_contract_checks_pulled_docker_id_against_archive_config_id(self):
        source = promote.REMOTE_PROMOTE
        for expected in (
            'frontend_runtime_image_id = str(image.get("frontend_archive_config_digest") or "").strip()',
            'release.get("frontend_archive_config_digest") != frontend_runtime_image_id',
            'observed_next_frontend != frontend_runtime_image_id',
            '"frontend_image_id":frontend_runtime_image_id',
        ):
            with self.subTest(expected=expected):
                self.assertIn(expected, source)
        self.assertNotIn('observed_next_frontend != frontend_image_id', source)

    def test_remote_contract_checks_backend_docker_id_against_archive_config_id(self):
        source = promote.REMOTE_PROMOTE
        for expected in (
            'next_runtime_image_id = str(image.get("archive_config_digest") or "").strip()',
            'observed_next != next_runtime_image_id',
            'release.get("archive_config_digest") != next_runtime_image_id',
            '"DEPLOYMENT_IMAGE_REF": next_runtime_image_id',
            'observed_promotion.get("DEPLOYMENT_IMAGE_REF") != next_runtime_image_id',
            '"image_id":next_runtime_image_id',
        ):
            with self.subTest(expected=expected):
                self.assertIn(expected, source)
        self.assertNotIn('observed_next != next_image_id', source)

    def test_remote_contract_refuses_a_shared_odoo_and_frontend_image(self):
        source = promote.REMOTE_PROMOTE
        self.assertIn('current_frontend_ref == current_image_ref', source)
        self.assertIn('frontend_ref == image_ref', source)

    def test_remote_contract_compiles_as_python(self):
        compile(promote.REMOTE_PROMOTE, "<remote-promote>", "exec")


if __name__ == "__main__":
    unittest.main()
