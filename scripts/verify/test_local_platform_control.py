from __future__ import annotations

import importlib.util
import os
import stat
import tempfile
import unittest
from pathlib import Path
from unittest import mock


ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location(
    "local_platform_control",
    ROOT / "scripts/dev/local_platform_control.py",
)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(MODULE)


class LocalPlatformControlTest(unittest.TestCase):
    def test_declaration_is_an_independent_platform_control_unit(self):
        declaration = MODULE.load_declaration()
        self.assertEqual(declaration["project"], "sc-local-platform")
        self.assertEqual(declaration["database"], "sc_platform_control")
        self.assertEqual(declaration["database_role"], "sc_platform_control_app")
        self.assertEqual(
            declaration["maintenance_role"],
            "sc_platform_control_maintenance",
        )
        self.assertEqual(declaration["module"], "smart_core")
        self.assertNotEqual(
            declaration["database_role"],
            declaration["maintenance_role"],
        )
        self.assertEqual(declaration["tenant_module_profile"], "product")
        product_modules = MODULE.tenant_product_modules(declaration)
        self.assertIn("smart_construction_bundle", product_modules)
        self.assertIn("smart_construction_seed", product_modules)
        self.assertNotIn("smart_construction_demo", product_modules)
        self.assertNotIn(
            "smart_construction_acceptance_fixture",
            product_modules,
        )
        self.assertEqual(
            MODULE.tenant_admin_group_xmlids(declaration),
            ["smart_construction_core.group_sc_cap_business_config_admin"],
        )

    def test_prepare_env_is_private_and_preserves_exact_identity(self):
        declaration = MODULE.load_declaration()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / ".env.dev"
            target = root / ".env.local.platform"
            source.write_text(
                "SC_ENTRY_SHARED_SECRET=entry-secret\n"
                "SC_ENTRY_ROUTE_VERSION=v1\n",
                encoding="utf-8",
            )
            prepared = MODULE.prepare_env(
                declaration=declaration,
                source_env=source,
                target_env=target,
            )
            self.assertEqual(prepared, target)
            self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o600)
            values = MODULE.parse_env(target)
            self.assertEqual(values["COMPOSE_PROJECT_NAME"], "sc-local-platform")
            self.assertEqual(values["DB_NAME"], "sc_platform_control")
            self.assertEqual(values["DB_USER"], "sc_platform_control_app")
            self.assertEqual(
                values["DB_MAINTENANCE_USER"],
                "sc_platform_control_maintenance",
            )
            self.assertEqual(values["ODOO_DBFILTER"], "^sc_platform_control$")
            self.assertEqual(values["SC_ALLOW_DEMO_DATA"], "0")
            self.assertEqual(values["SC_ENTRY_SHARED_SECRET"], "entry-secret")
            self.assertIn(
                "smart_construction_bundle",
                values["SC_TENANT_PRODUCT_MODULES"].split(","),
            )
            self.assertIn(
                "smart_construction_core.group_sc_cap_business_config_admin",
                values["SC_TENANT_ADMIN_GROUP_XMLIDS"].split(","),
            )
            first = target.read_text(encoding="utf-8")
            MODULE.prepare_env(
                declaration=declaration,
                source_env=source,
                target_env=target,
            )
            self.assertEqual(target.read_text(encoding="utf-8"), first)

    def test_prepare_env_rebinds_existing_identity_to_current_source(self):
        declaration = MODULE.load_declaration()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / ".env.dev"
            target = root / ".env.local.platform"
            source.write_text(
                "SC_ENTRY_SHARED_SECRET=entry-secret\n"
                "SC_ENTRY_ROUTE_VERSION=v1\n",
                encoding="utf-8",
            )
            target.write_text(
                "COMPOSE_PROJECT_NAME=sc-local-platform\n"
                "DB_NAME=sc_platform_control\n"
                "DB_USER=sc_platform_control_app\n"
                "DB_MAINTENANCE_USER=sc_platform_control_maintenance\n"
                "ODOO_DBFILTER=^sc_platform_control$\n"
                "DB_PASSWORD=preserved-secret\n"
                "SC_PRODUCT_ROOT=/stale/worktree\n"
                "SC_SOURCE_REVISION=" + "a" * 40 + "\n",
                encoding="utf-8",
            )
            with mock.patch.object(
                MODULE, "ROOT", root
            ), mock.patch.object(
                MODULE, "run", return_value=mock.Mock(stdout="b" * 40 + "\n")
            ):
                MODULE.prepare_env(
                    declaration=declaration,
                    source_env=source,
                    target_env=target,
                )
            values = MODULE.parse_env(target)
            self.assertEqual(values["SC_PRODUCT_ROOT"], str(root))
            self.assertEqual(values["SC_SOURCE_REVISION"], "b" * 40)
            self.assertEqual(values["SC_DEPLOY_ENV"], "local")
            self.assertEqual(
                values["FRONTEND_DIST_DIR"],
                str(root / "frontend/apps/web/dist-platform"),
            )
            self.assertEqual(values["DB_PASSWORD"], "preserved-secret")
            self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o600)

    def test_upgrade_module_uses_odoo_update_not_install(self):
        declaration = MODULE.load_declaration()
        env_file = Path("/tmp/local-platform-test.env")
        with mock.patch.object(
            MODULE,
            "parse_env",
            return_value={
                "DB_USER": declaration["database_role"],
                "DB_PASSWORD": "secret",
            },
        ), mock.patch.object(MODULE, "render_config") as render_config, mock.patch.object(
            MODULE, "compose"
        ) as compose:
            MODULE.upgrade_module(declaration, env_file)
        render_config.assert_called_once_with(declaration, env_file)
        command = compose.call_args.args[2:]
        self.assertIn("-u", command)
        self.assertNotIn("-i", command)
        self.assertEqual(command[-1], "--stop-after-init")

    def test_runtime_start_includes_the_public_entry_proxy(self):
        declaration = MODULE.load_declaration()
        env_file = Path("/tmp/local-platform-test.env")
        with mock.patch.object(MODULE, "compose") as compose:
            MODULE.start_runtime(declaration, env_file)
        command = compose.call_args.args[2:]
        self.assertEqual(
            list(command),
            ["up", "-d", "--wait", "odoo", "nginx"],
        )

    def test_compose_environment_cannot_inherit_sibling_profile_identity(self):
        declaration = MODULE.load_declaration()
        env_file = Path("/tmp/local-platform-test.env")
        with mock.patch.dict(
            os.environ,
            {
                "DB_DATA": "sc_local_dev_db_data",
                "COMPOSE_PROJECT_NAME": "sc-local-dev",
            },
            clear=False,
        ), mock.patch.object(
            MODULE,
            "parse_env",
            return_value={
                "DB_DATA": "sc_local_platform_db_data",
                "COMPOSE_PROJECT_NAME": "sc-local-platform",
            },
        ), mock.patch.object(MODULE, "run") as run:
            MODULE.compose(declaration, env_file, "ps")
        child_env = run.call_args.kwargs["env"]
        self.assertNotIn("DB_DATA", child_env)
        self.assertNotIn("COMPOSE_PROJECT_NAME", child_env)

    def test_runtime_start_can_force_process_reload_after_upgrade(self):
        declaration = MODULE.load_declaration()
        env_file = Path("/tmp/local-platform-test.env")
        with mock.patch.object(MODULE, "compose") as compose:
            MODULE.start_runtime(declaration, env_file, force_recreate=True)
        command = compose.call_args.args[2:]
        self.assertEqual(
            list(command),
            ["up", "-d", "--wait", "--force-recreate", "odoo", "nginx"],
        )

    def test_admin_credential_is_reconciled_without_printing_its_value(self):
        declaration = MODULE.load_declaration()
        env_file = Path("/tmp/local-platform-test.env")
        receipt = {
            "login": "admin",
            "matched": 1,
            "active": True,
            "authenticated": True,
            "writes": 0,
            "result": "unchanged",
        }
        result = mock.Mock(
            stdout=(
                "PLATFORM_ADMIN_BOOTSTRAP="
                + __import__("json").dumps(receipt, sort_keys=True)
                + "\n"
            )
        )
        with mock.patch.object(
            MODULE, "render_config"
        ) as render_config, mock.patch.object(
            MODULE, "compose", return_value=result
        ) as compose:
            observed = MODULE.sync_admin_credential(declaration, env_file)
        render_config.assert_called_once_with(declaration, env_file)
        compose.assert_called_once()
        command = list(compose.call_args.args[2:])
        self.assertEqual(command[:4], ["run", "--rm", "--no-deps", "--entrypoint"])
        self.assertIn("shell", command)
        self.assertIn("-d", command)
        self.assertIn(declaration["database"], command)
        self.assertNotIn("ADMIN_PASSWD", command)
        self.assertEqual(observed, receipt)

    def test_frontend_build_identity_is_written_from_the_exact_artifact(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            fingerprint = "a" * 64
            artifact = root / "frontend/apps/web/dist-platform/.build-sha256"
            artifact.parent.mkdir(parents=True)
            artifact.write_text(fingerprint + "\n", encoding="utf-8")
            env_file = root / ".env.local.platform"
            env_file.write_text(
                "FRONTEND_BUILD_SHA256=" + "0" * 64 + "\n",
                encoding="utf-8",
            )
            with mock.patch.object(MODULE, "ROOT", root):
                observed = MODULE.sync_frontend_build_identity(env_file)
            self.assertEqual(observed, fingerprint)
            self.assertEqual(
                MODULE.parse_env(env_file)["FRONTEND_BUILD_SHA256"],
                fingerprint,
            )


if __name__ == "__main__":
    unittest.main()
