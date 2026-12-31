#!/usr/bin/env python3
from __future__ import annotations

import copy
import importlib.util
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/release/production_formal_module_install.py"
SPEC = importlib.util.spec_from_file_location(
    "production_formal_module_install", SCRIPT
)
assert SPEC and SPEC.loader
tool = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(tool)

FRONTEND_DIGEST = "sha256:" + "e" * 64
FRONTEND_REFERENCE = "ghcr.io/lidefend/sce-frontend@" + FRONTEND_DIGEST


def valid_env() -> dict[str, str]:
    return {
        "ENV": "prod",
        "PROD_DANGER": "1",
        "TARGET_DB": "sc_production",
        "PRODUCTION_COMPOSE_PROJECT": "sc_production",
        "DEPLOYMENT_MODE": "FIRST_FRESH_DEPLOY",
        "CONFIRM_FORMAL_MODULE_INSTALL": "YES_INSTALL_MISSING_FORMAL_MODULES",
        "EXPECTED_RELEASE_SHA": tool.EXPECTED_SOURCE_SHA,
        "EXPECTED_IMAGE_DIGEST": tool.EXPECTED_IMAGE_DIGEST,
        "ODOO_IMAGE_REF": tool.EXPECTED_IMAGE_REFERENCE,
        "FRONTEND_IMAGE_REF": FRONTEND_REFERENCE,
        "EXPECTED_FRONTEND_IMAGE_DIGEST": FRONTEND_DIGEST,
        "BACKUP_CONFIG_SOURCE": str(tool.BACKUP_CONFIG_PATH),
        "BACKUP_ROOT": tool.BACKUP_ROOT,
        "BACKUP_TARGET_DB": "sc_production",
        "BACKUP_DB_CONTAINER": "sc_production-db-1",
        "BACKUP_ODOO_CONTAINER": "sc_production-odoo-1",
        "BACKUP_DB_USER": "odoo",
        "BACKUP_FILESTORE_ROOT": "/opt/sce-runtime/filestore",
    }


def valid_state(*, installed_targets: tuple[str, ...] = ()) -> dict:
    formal = tool._load_product_modules()
    states = {name: "installed" for name in formal}
    for name in tool.TARGET_MODULES:
        if name not in installed_targets:
            states[name] = "uninstalled"
    manifests = {}
    for name in tool.TARGET_MODULES:
        manifests[name] = {
            "source_exists": True,
            "installable": True,
            "depends": list(tool.EXPECTED_DEPENDENCIES[name]),
            "data": list(tool.EXPECTED_DATA_FILES[name]),
            "demo": [],
            "post_init_hook": "",
            "xml_operations": [],
        }
    manifests["smart_construction_seed"]["post_init_hook"] = "post_init_hook"
    manifests["smart_construction_seed"]["xml_operations"] = [
        {
            "file": "data/sc_seed_dictionary_contract.xml",
            "kind": "record",
            "model": "sc.dictionary",
            "name": "",
        }
        for _index in range(5)
    ]
    return {
        "database": "sc_production",
        "formal_modules": list(formal),
        "module_states": states,
        "pending_module_operations": 0,
        "demo_fixture_module_count": 0,
        "business_record_counts": {
            name: 0 for name in tool.BUSINESS_MODELS
        },
        "historical_data_imported": False,
        "admin_login": "admin",
        "active_admin_count": 1,
        "active_admin_is_target": True,
        "seed_enabled": "0",
        "seed_profile_configured": False,
        "seed_runtime_overrides": [],
        "target_manifests": manifests,
        "host": {
            "compose_project": "sc_production",
            "healthy_containers": list(tool.PRODUCTION_CONTAINERS),
            "volume_count": 6,
            "image_digest_match": True,
            "oci_revision_match": True,
            "container_revision_match": True,
        },
    }


class FakeOperations:
    def __init__(
        self,
        before=None,
        after=None,
        *,
        backup_error=False,
        nginx_after="same",
    ):
        self.before = before or valid_state()
        self.after = after or valid_state(installed_targets=tool.TARGET_MODULES)
        self.backup_error = backup_error
        self.nginx_after = nginx_after
        self.collect_calls = 0
        self.backup_calls = 0
        self.install_calls = []
        self.nginx_calls = 0
        self.events = []

    def collect_state(self, _formal):
        self.collect_calls += 1
        return copy.deepcopy(self.before if self.collect_calls == 1 else self.after)

    def backup(self):
        self.backup_calls += 1
        self.events.append("backup")
        if self.backup_error:
            raise tool.FormalModuleInstallError("backup failed")
        return "/var/backups/scems/production/sc_production-test"

    def install(self, modules):
        self.events.append("install")
        self.install_calls.append(tuple(modules))

    def nginx_fingerprint(self):
        self.nginx_calls += 1
        return "same" if self.nginx_calls == 1 else self.nginx_after


class InvocationGuardTests(unittest.TestCase):
    def _write_backup_config(self, directory: str, content: str) -> Path:
        path = Path(directory) / "production-backup.env"
        path.write_text(content, encoding="utf-8")
        path.chmod(0o600)
        return path

    def _valid_backup_config(self) -> str:
        return "\n".join(
            (
                f"BACKUP_ROOT={tool.BACKUP_ROOT}",
                "BACKUP_TARGET_DB=sc_production",
                "BACKUP_DB_CONTAINER=sc_production-db-1",
                "BACKUP_ODOO_CONTAINER=sc_production-odoo-1",
                "BACKUP_DB_USER=odoo",
                "BACKUP_FILESTORE_ROOT=/opt/sce-runtime/filestore",
                "",
            )
        )

    def test_fixed_backup_configuration_is_loaded_without_shell_evaluation(self):
        with tempfile.TemporaryDirectory() as directory:
            path = self._write_backup_config(
                directory, self._valid_backup_config()
            )
            original_path = tool.BACKUP_CONFIG_PATH
            tool.BACKUP_CONFIG_PATH = path
            try:
                resolved = tool.load_backup_configuration(
                    path,
                    {"ENV": "prod"},
                    expected_uid=os.getuid(),
                    expected_gid=os.getgid(),
                )
            finally:
                tool.BACKUP_CONFIG_PATH = original_path
            self.assertEqual(resolved["BACKUP_ROOT"], tool.BACKUP_ROOT)
            self.assertEqual(resolved["BACKUP_DB_USER"], "odoo")
            self.assertEqual(resolved["BACKUP_CONFIG_SOURCE"], str(path))

    def test_versioned_backup_configuration_template_matches_fixed_contract(self):
        template = (
            ROOT / "deploy/production-backup/production-backup.env.example"
        ).read_text(encoding="utf-8")
        self.assertEqual(
            set(
                line.split("=", 1)[0]
                for line in template.splitlines()
                if line
            ),
            set(tool.BACKUP_CONFIG_KEYS),
        )
        self.assertIn(f"BACKUP_ROOT={tool.BACKUP_ROOT}", template)
        self.assertIn("BACKUP_DB_CONTAINER=sc_production-db-1", template)
        self.assertIn("BACKUP_ODOO_CONTAINER=sc_production-odoo-1", template)

    def test_backup_configuration_rejects_process_override(self):
        with tempfile.TemporaryDirectory() as directory:
            path = self._write_backup_config(
                directory, self._valid_backup_config()
            )
            original_path = tool.BACKUP_CONFIG_PATH
            tool.BACKUP_CONFIG_PATH = path
            try:
                with self.assertRaisesRegex(
                    tool.FormalModuleInstallError, "override"
                ):
                    tool.load_backup_configuration(
                        path,
                        {"BACKUP_ROOT": "/tmp/override"},
                        expected_uid=os.getuid(),
                        expected_gid=os.getgid(),
                    )
            finally:
                tool.BACKUP_CONFIG_PATH = original_path

    def test_backup_configuration_rejects_unsafe_mode(self):
        with tempfile.TemporaryDirectory() as directory:
            path = self._write_backup_config(
                directory, self._valid_backup_config()
            )
            path.chmod(0o640)
            original_path = tool.BACKUP_CONFIG_PATH
            tool.BACKUP_CONFIG_PATH = path
            try:
                with self.assertRaisesRegex(
                    tool.FormalModuleInstallError, "0600"
                ):
                    tool.load_backup_configuration(
                        path,
                        {},
                        expected_uid=os.getuid(),
                        expected_gid=os.getgid(),
                    )
            finally:
                tool.BACKUP_CONFIG_PATH = original_path

    def test_backup_configuration_rejects_symlink(self):
        with tempfile.TemporaryDirectory() as directory:
            target = self._write_backup_config(
                directory, self._valid_backup_config()
            )
            path = Path(directory) / "linked.env"
            path.symlink_to(target)
            original_path = tool.BACKUP_CONFIG_PATH
            tool.BACKUP_CONFIG_PATH = path
            try:
                with self.assertRaisesRegex(
                    tool.FormalModuleInstallError, "non-symlink"
                ):
                    tool.load_backup_configuration(
                        path,
                        {},
                        expected_uid=os.getuid(),
                        expected_gid=os.getgid(),
                    )
            finally:
                tool.BACKUP_CONFIG_PATH = original_path

    def test_backup_configuration_rejects_unknown_duplicate_and_missing_keys(self):
        invalid_values = (
            self._valid_backup_config() + "UNEXPECTED=value\n",
            self._valid_backup_config() + f"BACKUP_ROOT={tool.BACKUP_ROOT}\n",
            "BACKUP_ROOT=" + tool.BACKUP_ROOT + "\n",
        )
        for content in invalid_values:
            with self.subTest(content=content):
                with tempfile.TemporaryDirectory() as directory:
                    path = self._write_backup_config(directory, content)
                    original_path = tool.BACKUP_CONFIG_PATH
                    tool.BACKUP_CONFIG_PATH = path
                    try:
                        with self.assertRaises(tool.FormalModuleInstallError):
                            tool.load_backup_configuration(
                                path,
                                {},
                                expected_uid=os.getuid(),
                                expected_gid=os.getgid(),
                            )
                    finally:
                        tool.BACKUP_CONFIG_PATH = original_path

    def test_backup_configuration_rejects_identity_drift(self):
        for old, new in (
            (tool.BACKUP_ROOT, "/tmp/backup"),
            ("sc_production-db-1", "other-db-1"),
            ("sc_production", "sc_prod"),
            ("/opt/sce-runtime/filestore", "/var/lib/odoo"),
        ):
            with self.subTest(value=new):
                with tempfile.TemporaryDirectory() as directory:
                    path = self._write_backup_config(
                        directory, self._valid_backup_config().replace(old, new)
                    )
                    original_path = tool.BACKUP_CONFIG_PATH
                    tool.BACKUP_CONFIG_PATH = path
                    try:
                        with self.assertRaises(tool.FormalModuleInstallError):
                            tool.load_backup_configuration(
                                path,
                                {},
                                expected_uid=os.getuid(),
                                expected_gid=os.getgid(),
                            )
                    finally:
                        tool.BACKUP_CONFIG_PATH = original_path

    def test_missing_prod_danger_is_rejected(self):
        active = valid_env()
        active.pop("PROD_DANGER")
        with self.assertRaises(tool.FormalModuleInstallError):
            tool.validate_invocation(active)

    def test_missing_frontend_image_identity_is_rejected(self):
        for name in ("FRONTEND_IMAGE_REF", "EXPECTED_FRONTEND_IMAGE_DIGEST"):
            with self.subTest(name=name):
                active = valid_env()
                active.pop(name)
                with self.assertRaisesRegex(
                    tool.FormalModuleInstallError, "frontend"
                ):
                    tool.validate_invocation(active)

    def test_frontend_image_must_be_distinct_from_odoo(self):
        active = valid_env()
        active["FRONTEND_IMAGE_REF"] = tool.EXPECTED_IMAGE_REFERENCE
        active["EXPECTED_FRONTEND_IMAGE_DIGEST"] = tool.EXPECTED_IMAGE_DIGEST
        with self.assertRaisesRegex(tool.FormalModuleInstallError, "distinct"):
            tool.validate_invocation(active)

    def test_frontend_digest_must_match_its_own_reference(self):
        active = valid_env()
        active["EXPECTED_FRONTEND_IMAGE_DIGEST"] = "sha256:" + "f" * 64
        with self.assertRaisesRegex(tool.FormalModuleInstallError, "frontend"):
            tool.validate_invocation(active)

    def test_frontend_digest_format_is_enforced(self):
        active = valid_env()
        active["EXPECTED_FRONTEND_IMAGE_DIGEST"] = "sha256:xyz"
        active["FRONTEND_IMAGE_REF"] = "ghcr.io/lidefend/sce-frontend@sha256:xyz"
        with self.assertRaisesRegex(tool.FormalModuleInstallError, "frontend"):
            tool.validate_invocation(active)

    def test_frontend_image_repository_is_pinned(self):
        active = valid_env()
        active["FRONTEND_IMAGE_REF"] = "ghcr.io/example/frontend@" + FRONTEND_DIGEST
        with self.assertRaisesRegex(tool.FormalModuleInstallError, "repository"):
            tool.validate_invocation(active)

    def test_non_production_environment_is_rejected(self):
        active = valid_env()
        active["ENV"] = "test"
        with self.assertRaises(tool.FormalModuleInstallError):
            tool.validate_invocation(active)

    def test_database_drift_is_rejected(self):
        active = valid_env()
        active["TARGET_DB"] = "other"
        with self.assertRaises(tool.FormalModuleInstallError):
            tool.validate_invocation(active)

    def test_confirmation_must_be_exact(self):
        for value in ("", "yes", "YES_INSTALL_MODULES"):
            active = valid_env()
            active["CONFIRM_FORMAL_MODULE_INSTALL"] = value
            with self.assertRaises(tool.FormalModuleInstallError):
                tool.validate_invocation(active)

    def test_caller_cannot_inject_a_fourth_module(self):
        for variable in tool.CALLER_MODULE_VARIABLES:
            active = valid_env()
            active[variable] = "unexpected_module"
            with self.assertRaises(tool.FormalModuleInstallError):
                tool.validate_invocation(active)


class StubProductionOperations(tool.ProductionOperations):
    def __init__(
        self,
        env,
        *,
        nginx_image=FRONTEND_REFERENCE,
        odoo_env=None,
        labels=None,
    ):
        super().__init__(env)
        self.nginx_image = nginx_image
        self.odoo_env = (
            odoo_env
            if odoo_env is not None
            else ["SC_SOURCE_REVISION=" + tool.EXPECTED_SOURCE_SHA]
        )
        self.labels = dict(labels or {})
        self.calls = []
        self.state = {
            key: value for key, value in valid_state().items() if key != "host"
        }

    @staticmethod
    def _container(name, image, identifier, env=None):
        return {
            "Name": "/" + name,
            "State": {"Health": {"Status": "healthy"}},
            "Config": {"Image": image, "Env": list(env or [])},
            "Image": identifier,
        }

    def _inventory(self):
        return [
            self._container(
                "sc_production-db-1",
                "postgres@sha256:" + "c" * 64,
                "sha256:" + "3" * 64,
            ),
            self._container(
                "sc_production-redis-1",
                "redis@sha256:" + "d" * 64,
                "sha256:" + "4" * 64,
            ),
            self._container(
                "sc_production-odoo-1",
                tool.EXPECTED_IMAGE_REFERENCE,
                "sha256:" + "1" * 64,
                self.odoo_env,
            ),
            self._container(
                "sc_production-nginx-1",
                self.nginx_image,
                "sha256:" + "2" * 64,
            ),
        ]

    def _run(self, args, *, input_text=None):
        self.calls.append(list(args))
        if args[:3] == ["docker", "compose", "-f"]:
            if args[-2:] == ["nginx", "-T"]:
                return subprocess.CompletedProcess(args, 0, "nginx config\n", "")
            return subprocess.CompletedProcess(
                args,
                0,
                "FORMAL_MODULE_STATE=" + json.dumps(self.state) + "\n",
                "",
            )
        if args[:2] == ["docker", "inspect"]:
            return subprocess.CompletedProcess(
                args, 0, json.dumps(self._inventory()), ""
            )
        if args[:3] == ["docker", "image", "inspect"]:
            revision = self.labels.get(args[3], tool.EXPECTED_SOURCE_SHA)
            return subprocess.CompletedProcess(
                args,
                0,
                json.dumps(
                    [
                        {
                            "Config": {
                                "Labels": {
                                    "org.opencontainers.image.revision": revision
                                }
                            }
                        }
                    ]
                ),
                "",
            )
        if args[:3] == ["docker", "volume", "inspect"]:
            return subprocess.CompletedProcess(args, 0, "", "")
        raise AssertionError(f"unexpected command: {args}")


class CollectStateTests(unittest.TestCase):
    def operations(self, **kwargs):
        env = dict(valid_env())
        env.update(
            {
                "SC_DATABASE_VOLUME": "database",
                "SC_REDIS_VOLUME": "redis",
                "SC_FILESTORE_VOLUME": "filestore",
                "SC_SESSION_VOLUME": "sessions",
                "SC_TMP_VOLUME": "tmp",
                "SC_LOG_VOLUME": "logs",
            }
        )
        return StubProductionOperations(env, **kwargs)

    def test_collect_state_binds_odoo_and_frontend_images_independently(self):
        operations = self.operations()
        state = operations.collect_state(tool._load_product_modules())
        operations.nginx_fingerprint()
        self.assertTrue(state["host"]["image_digest_match"])
        self.assertTrue(state["host"]["oci_revision_match"])
        self.assertTrue(state["host"]["container_revision_match"])
        self.assertIn(
            operations.compose + ["exec", "-T", "nginx", "nginx", "-T"],
            operations.calls,
        )
        self.assertNotIn(["nginx", "-T"], operations.calls)
        tool.validate_before(state, tool._load_product_modules())

    def test_nginx_container_must_run_the_frontend_image(self):
        operations = self.operations(nginx_image=tool.EXPECTED_IMAGE_REFERENCE)
        state = operations.collect_state(tool._load_product_modules())
        self.assertFalse(state["host"]["image_digest_match"])
        with self.assertRaisesRegex(tool.FormalModuleInstallError, "digest"):
            tool.validate_before(state, tool._load_product_modules())

    def test_frontend_digest_must_match_the_configured_identity(self):
        other = "ghcr.io/lidefend/sce-frontend@sha256:" + "f" * 64
        operations = self.operations(nginx_image=other)
        state = operations.collect_state(tool._load_product_modules())
        self.assertFalse(state["host"]["image_digest_match"])
        with self.assertRaises(tool.FormalModuleInstallError):
            tool.validate_before(state, tool._load_product_modules())

    def test_oci_revision_mismatch_on_the_frontend_fails_closed(self):
        operations = self.operations(labels={"sha256:" + "2" * 64: "f" * 40})
        state = operations.collect_state(tool._load_product_modules())
        self.assertFalse(state["host"]["oci_revision_match"])
        with self.assertRaisesRegex(tool.FormalModuleInstallError, "OCI revision"):
            tool.validate_before(state, tool._load_product_modules())

    def test_odoo_container_revision_is_still_checked(self):
        operations = self.operations(odoo_env=["TARGET_DB=sc_production"])
        state = operations.collect_state(tool._load_product_modules())
        self.assertFalse(state["host"]["container_revision_match"])
        with self.assertRaisesRegex(
            tool.FormalModuleInstallError, "container source revision"
        ):
            tool.validate_before(state, tool._load_product_modules())


class ModuleBoundaryTests(unittest.TestCase):
    def test_allowlist_is_exactly_three_modules(self):
        self.assertEqual(
            set(tool.TARGET_MODULES),
            {
                "sc_norm_engine",
                "smart_construction_bootstrap",
                "smart_construction_seed",
            },
        )

    def test_bootstrap_precedes_seed_by_manifest_topology(self):
        order = tool.validate_source_boundary(valid_state())
        self.assertLess(
            order.index("smart_construction_bootstrap"),
            order.index("smart_construction_seed"),
        )

    def test_already_installed_target_is_safely_skipped(self):
        before = valid_state(
            installed_targets=("smart_construction_bootstrap",)
        )
        operations = FakeOperations(before=before)
        tool.orchestrate(valid_env(), operations)
        self.assertNotIn(
            "smart_construction_bootstrap", operations.install_calls[0]
        )

    def test_unexpected_module_state_is_rejected(self):
        state = valid_state()
        state["module_states"]["sc_norm_engine"] = "to install"
        with self.assertRaises(tool.FormalModuleInstallError):
            tool.validate_before(state, tool._load_product_modules())

    def test_pending_module_operation_is_rejected(self):
        state = valid_state()
        state["pending_module_operations"] = 1
        with self.assertRaises(tool.FormalModuleInstallError):
            tool.validate_before(state, tool._load_product_modules())

    def test_historical_data_is_rejected(self):
        state = valid_state()
        state["historical_data_imported"] = True
        with self.assertRaises(tool.FormalModuleInstallError):
            tool.validate_before(state, tool._load_product_modules())

    def test_business_records_are_rejected(self):
        state = valid_state()
        state["business_record_counts"]["project.project"] = 1
        with self.assertRaises(tool.FormalModuleInstallError):
            tool.validate_before(state, tool._load_product_modules())

    def test_seed_enabled_is_rejected(self):
        state = valid_state()
        state["seed_enabled"] = "1"
        with self.assertRaises(tool.FormalModuleInstallError):
            tool.validate_before(state, tool._load_product_modules())

    def test_dynamic_seed_override_is_rejected(self):
        state = valid_state()
        state["seed_runtime_overrides"] = ["SC_SEED_ENABLED"]
        with self.assertRaises(tool.FormalModuleInstallError):
            tool.validate_before(state, tool._load_product_modules())

    def test_demo_or_fixture_risk_is_rejected(self):
        state = valid_state()
        state["target_manifests"]["smart_construction_seed"]["demo"] = [
            "demo/example.xml"
        ]
        with self.assertRaises(tool.FormalModuleInstallError):
            tool.validate_before(state, tool._load_product_modules())

    def test_seed_business_data_boundary_is_exact(self):
        state = valid_state()
        state["target_manifests"]["smart_construction_seed"][
            "xml_operations"
        ][0]["model"] = "project.project"
        with self.assertRaises(tool.FormalModuleInstallError):
            tool.validate_before(state, tool._load_product_modules())


class InstallCommandTests(unittest.TestCase):
    def test_formal_module_install_loads_the_declared_runtime_language(self):
        operations = tool.ProductionOperations(valid_env())
        calls = []

        def capture(args, *, input_text=None):
            calls.append(list(args))
            return subprocess.CompletedProcess(args, 0, "", "")

        operations._run = capture
        operations.install(("smart_construction_bootstrap",))
        command = " ".join(str(item) for item in calls[0])
        self.assertIn("-i \"$FORMAL_MODULE_ALLOWLIST\"", command)
        self.assertIn("--load-language=zh_CN", command)


class OrchestrationTests(unittest.TestCase):
    def test_backup_failure_causes_zero_install_calls(self):
        operations = FakeOperations(backup_error=True)
        with self.assertRaises(tool.FormalModuleInstallError):
            tool.orchestrate(valid_env(), operations)
        self.assertEqual(operations.install_calls, [])

    def test_one_install_call_contains_only_ordered_missing_modules(self):
        operations = FakeOperations()
        result = tool.orchestrate(valid_env(), operations)
        self.assertEqual(len(operations.install_calls), 1)
        self.assertEqual(
            set(operations.install_calls[0]), set(tool.TARGET_MODULES)
        )
        self.assertEqual(result["formal_modules_installed"], 10)
        self.assertEqual(operations.events, ["backup", "install"])

    def test_postflight_requires_ten_of_ten(self):
        after = valid_state(installed_targets=tool.TARGET_MODULES)
        after["module_states"]["sc_norm_engine"] = "uninstalled"
        operations = FakeOperations(after=after)
        with self.assertRaises(tool.FormalModuleInstallError):
            tool.orchestrate(valid_env(), operations)

    def test_postflight_rejects_pending_state(self):
        after = valid_state(installed_targets=tool.TARGET_MODULES)
        after["pending_module_operations"] = 1
        operations = FakeOperations(after=after)
        with self.assertRaises(tool.FormalModuleInstallError):
            tool.orchestrate(valid_env(), operations)

    def test_complete_state_is_a_noop_without_backup(self):
        complete = valid_state(installed_targets=tool.TARGET_MODULES)
        operations = FakeOperations(before=complete)
        result = tool.orchestrate(valid_env(), operations)
        self.assertEqual(operations.backup_calls, 0)
        self.assertEqual(operations.install_calls, [])
        self.assertEqual(result["backup"], "NOT_REQUIRED_ALREADY_COMPLETE")

    def test_nginx_fingerprint_change_is_rejected(self):
        operations = FakeOperations(nginx_after="changed")
        with self.assertRaises(tool.FormalModuleInstallError):
            tool.orchestrate(valid_env(), operations)

    def test_static_source_forbids_broad_install_and_side_effects(self):
        source = SCRIPT.read_text(encoding="utf-8")
        self.assertNotIn("-i all", source)
        self.assertNotIn(" -u ", source)
        self.assertNotIn(".execute(", source)
        self.assertNotIn("FORMAL_ACCEPTANCE_PASSWORD", source)
        self.assertNotIn("SC_BOOTSTRAP_ADMIN_PASSWORD", source)
        self.assertNotIn("nginx -s reload", source)
        self.assertNotIn("systemctl reload", source)
        self.assertNotIn('self._run(["nginx", "-T"])', source)
        self.assertNotIn('"NGINX_IMAGE_REF": EXPECTED_IMAGE_REFERENCE', source)
        self.assertIn(
            'self.compose + ["exec", "-T", "nginx", "nginx", "-T"]', source
        )
        self.assertIn('"FRONTEND_IMAGE_REF"', source)
        self.assertIn('"EXPECTED_FRONTEND_IMAGE_DIGEST"', source)
        self.assertEqual(source.count("operations.install(ordered_missing)"), 1)
        self.assertIn(
            "module.validate_backup(directory, require_artifact_contract=True)",
            source,
        )
        self.assertLess(
            source.index(
                "module.validate_backup("
                "directory, require_artifact_contract=True)"
            ),
            source.index("operations.install(ordered_missing)"),
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
