#!/usr/bin/env python3
from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]


class FrontendReleaseLocalEntryTest(unittest.TestCase):
    def test_profile_load_restores_acceptance_stamp_after_base_environment(self) -> None:
        source = (ROOT / "scripts/dev/frontend_acceptance_runtime.sh").read_text()
        loader = source.split("load_profile() {", 1)[1].split("\n}\n", 1)[0]
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            identity = root / "config/acceptance/isolated_entry_identity.v1.env"
            identity.parent.mkdir(parents=True)
            identity.write_text("SC_ENTRY_SHARED_SECRET=acceptance-only\nSC_ENTRY_ROUTE_VERSION=acceptance-version\n")
            base = root / "base.env"
            base.write_text("SC_ENTRY_SHARED_SECRET=unrelated-base\nSC_ENTRY_ROUTE_VERSION=other-version\n")
            script = """
set -eu
python3() {
  if [[ "$*" == *--get* ]]; then echo "$BASE_ENV";
  else echo SC_ACCEPTANCE_CREDENTIAL_CONTAINER=fixture; fi
}
docker() { return 0; }
container_env_value() { echo test-value; }
""" + "load_profile() {" + loader + "\n}\n" + """
load_profile
[[ "$SC_ENTRY_SHARED_SECRET" == acceptance-only ]]
[[ "$SC_ENTRY_ROUTE_VERSION" == acceptance-version ]]
[[ "$DB_USER" == test-value && "$DB_PASSWORD" == test-value ]]
"""
            env = dict(os.environ, ROOT_DIR=str(root), BASE_ENV=str(base),
                       PROFILE="local", PROFILE_RESOLVER="stub")
            result = subprocess.run(["bash", "-c", script], env=env, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_profile_load_binds_fixture_scope_to_isolated_carrier(self) -> None:
        source = (ROOT / "scripts/dev/frontend_acceptance_runtime.sh").read_text(
            encoding="utf-8"
        )
        loader = source.split("load_profile() {", 1)[1].split("\n}\n", 1)[0]
        self.assertIn("local) requested_fixture_scope=acceptance", loader)
        self.assertIn("candidate) requested_fixture_scope=candidate", loader)
        self.assertIn(
            'export SC_ACCEPTANCE_FIXTURE_SCOPE="$requested_fixture_scope"', loader
        )

    def test_cached_restore_is_offline_frozen_and_script_free(self) -> None:
        source = (ROOT / "scripts/dev/frontend_cached_dependencies_restore.sh").read_text(
            encoding="utf-8"
        )
        self.assertIn("--offline --frozen-lockfile --ignore-scripts", source)
        self.assertIn('sha256sum "$lockfile"', source)
        self.assertIn("frontend/node_modules/.pnpm", source)
        self.assertIn("frontend/apps/web/node_modules/.bin/eslint", source)
        self.assertIn('find "$ROOT_DIR/frontend" -type l -name node_modules', source)
        self.assertIn('unlink "$projection"', source)
        self.assertIn("DENY foreign node_modules symlink", source)

        preview = (ROOT / "scripts/dev/frontend_standard_preview.py").read_text(
            encoding="utf-8"
        )
        self.assertIn("DEPENDENCY_PROJECTIONS", preview)
        self.assertIn("str((ROOT / relative).resolve())", preview)
        self.assertIn("digest.update(json.dumps(projections", preview)

    def test_local_release_entry_orders_cache_preflight_and_real_audit(self) -> None:
        source = (ROOT / "make/frontend.mk").read_text(encoding="utf-8")
        block = source.split("verify.frontend.release.local:", 1)[1].split("\n\n", 1)[0]
        self.assertIn("confirm.frontend.release.audit", block.splitlines()[0])
        self.assertIn("fe.install.cached", block)
        self.assertLess(block.index("release-preflight"), block.index("fe.install.cached"))
        self.assertIn("frontend_acceptance_operation_entry.sh release-audit", block)
        runtime = (ROOT / "scripts/dev/frontend_acceptance_runtime.sh").read_text(
            encoding="utf-8"
        )
        audit = runtime.split("release-audit)", 1)[1].split(";;", 1)[0]
        self.assertLess(audit.index("preflight"), audit.index("verify.frontend.release.audit"))
        self.assertIn("frontend_acceptance_make_identity.sh", audit)
        self.assertIn("frontend_acceptance_make verify.frontend.release.audit", audit)
        release_preflight = runtime.split("release-preflight)", 1)[1].split(";;", 1)[0]
        self.assertIn("frontend lifecycle is active owner=", release_preflight)
        self.assertIn("untracked frontend listener", release_preflight)

    def test_local_release_entry_requires_explicit_frozen_lane_confirmation(self) -> None:
        source = (ROOT / "make/frontend.mk").read_text(encoding="utf-8")
        confirmation = source.split("confirm.frontend.release.audit:", 1)[1].split(
            "verify.frontend.release.local:", 1
        )[0]
        self.assertIn("CONFIRM_FRONTEND_RELEASE_AUDIT", confirmation)
        self.assertIn("RUN_FROZEN_FRONTEND_RELEASE_AUDIT", confirmation)
        self.assertIn("not a daily-development target", confirmation)

    def test_contract_receipt_runtime_identity_is_aligned_before_resolution(self) -> None:
        source = (ROOT / "make/frontend.mk").read_text(encoding="utf-8")
        receipt = source.split("acceptance.runtime.contract_receipt:", 1)[1].split(
            "\n\n", 1
        )[0]
        self.assertNotIn("backend.acceptance.up", receipt)

        browser = source.split(
            "verify.frontend.list_surface_structure.browser:", 1
        )[1].split("\n\n", 1)[0]
        self.assertIn("acceptance.runtime.contract_receipt", browser)
        self.assertIn("verify.frontend.list_surface_search_contract.unit", browser)

        runtime = (ROOT / "scripts/dev/frontend_acceptance_runtime.sh").read_text(
            encoding="utf-8"
        )
        prerequisite = runtime.split("      standard-contract-prerequisite)", 1)[
            1
        ].split("        ;;", 1)[0]
        self.assertIn(
            'served_sha="$(container_env_value "$BACKEND_ACCEPTANCE_NAME" SC_SOURCE_REVISION)"',
            prerequisite,
        )
        self.assertIn('[[ "$served_sha" == "$expected_sha" ]]', prerequisite)
        self.assertLess(
            prerequisite.index('[[ "$served_sha" == "$expected_sha" ]]'),
            prerequisite.index("frontend_delivery_hardening_runtime_ids.py"),
        )

    def test_acceptance_integration_prepare_is_explicit_ordered_and_non_interfering(self) -> None:
        source = (ROOT / "make/frontend.mk").read_text(encoding="utf-8")
        receipt = source.split("acceptance.runtime.contract_receipt:", 1)[1].split(
            "\n\n", 1
        )[0]
        self.assertNotIn("backend.acceptance.up", receipt.splitlines()[0])

        prepare = source.split(
            "acceptance.runtime.integration.prepare:", 1
        )[1].split("\n\n", 1)[0]
        prepared_steps = [
            "frontend.standard.preview.build",
            "frontend.standard.preview.up",
            "backend.acceptance.up",
            "acceptance.runtime.contract_receipt",
        ]
        positions = [prepare.index(step) for step in prepared_steps]
        self.assertEqual(positions, sorted(positions))

        integration = source.split(
            "verify.frontend.acceptance.integration:", 1
        )[1].split("\n\n", 1)[0]
        self.assertIn("acceptance_evolution_integration.py", integration)
        self.assertIn("--execute", integration)
        self.assertIn(
            "--prepare-target acceptance.runtime.integration.prepare",
            integration,
        )
        self.assertIn("SC_ACCEPTANCE_FULL_REASON", integration)
        self.assertIn("SC_ACCEPTANCE_REVERIFY_SUITES", integration)
        self.assertNotIn(
            "verify.frontend.presentation.local.browser.internal",
            integration,
        )
        self.assertNotIn("acceptance.evidence.record.integration", integration)

        planning = source.split("acceptance.integration.plan:", 1)[1].split(
            "\n\n", 1
        )[0]
        self.assertIn("acceptance_evolution_integration.py", planning)
        self.assertNotIn("--execute", planning)

        runtime = (ROOT / "scripts/dev/frontend_acceptance_runtime.sh").read_text(
            encoding="utf-8"
        )
        preview = runtime.split("  standard-page-build|standard-page-up)", 1)[1].split(
            "    ;;\n", 1
        )[0]
        self.assertIn("preflight", preview)
        self.assertIn("frontend_standard_preview.py", preview)
        self.assertNotIn("validate_backend_resource_identity", preview)

    def test_direct_runtime_is_denied_before_any_mutator(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            marker = root / "docker-called"
            fake_docker = root / "docker"
            fake_docker.write_text(
                f"#!/bin/sh\ntouch '{marker}'\nexit 0\n", encoding="utf-8"
            )
            fake_docker.chmod(0o755)
            environment = dict(os.environ)
            environment.pop("SC_FRONTEND_ACCEPTANCE_RUNTIME_ENTRY", None)
            environment["PATH"] = f"{root}:{environment['PATH']}"
            result = subprocess.run(
                ["bash", str(ROOT / "scripts/dev/frontend_acceptance_runtime.sh"), "db-ensure"],
                cwd=ROOT,
                env=environment,
                text=True,
                capture_output=True,
            )
            self.assertEqual(result.returncode, 2)
            self.assertIn("governed frontend acceptance Make target", result.stderr)
            self.assertFalse(marker.exists())

    def test_empty_fixture_password_is_denied_before_lock_side_effect(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            isolated_root = Path(temporary)
            environment = dict(os.environ)
            environment.update(
                {
                    "ROOT_DIR": str(isolated_root),
                    "SC_ACCEPTANCE_FIXTURE_PASSWORD": "",
                }
            )
            result = subprocess.run(
                ["bash", str(ROOT / "scripts/test/frontend_productization_fixture.sh")],
                cwd=ROOT,
                env=environment,
                text=True,
                capture_output=True,
            )
            self.assertEqual(result.returncode, 24)
            self.assertFalse((isolated_root / ".runtime").exists())

    def test_collection_lifecycle_reuses_canonical_governed_targets(self) -> None:
        source = (ROOT / "make/dev.mk").read_text(encoding="utf-8")
        expected = {
            "backend.collection.acceptance.up": "backend.acceptance.up",
            "backend.collection.acceptance.down": "backend.acceptance.down",
            "frontend.collection.acceptance.up": "frontend.acceptance.up",
            "frontend.collection.acceptance.down": "frontend.acceptance.down",
        }
        for target, canonical in expected.items():
            self.assertIn(f"{target}: {canonical}", source)
        self.assertNotIn("BACKEND_ACCEPTANCE_PORT=18102", source)
        self.assertNotIn("FRONTEND_ACCEPTANCE_PORT=5192", source)
        browser = (
            ROOT / "scripts/verify/collection_view_semantics_browser.mjs"
        ).read_text(encoding="utf-8")
        self.assertIn("http://127.0.0.1:5175", browser)
        self.assertNotIn("http://127.0.0.1:5192", browser)

    def test_nested_database_make_calls_keep_managed_project_identity(self) -> None:
        source = (ROOT / "scripts/test/frontend_acceptance_db_ensure.sh").read_text(
            encoding="utf-8"
        )
        self.assertIn("frontend_acceptance_make_identity.sh", source)
        self.assertIn("frontend_acceptance_make db.create", source)
        self.assertIn("frontend_acceptance_make mod.install", source)
        self.assertIn('if [[ "$fresh_database" == "1" ]]; then', source)
        self.assertIn("[db] created: ${DB_NAME}", source)
        self.assertIn("[db] exists-empty: ${DB_NAME}", source)
        self.assertIn("[db] exists: ${DB_NAME}", source)
        self.assertIn("unexpected db.create result", source)
        fresh_check = source.index("[frontend.acceptance.fresh-install]")
        smart_core_upgrade = source.index(
            "frontend_acceptance_make mod.upgrade \\\n    MODULE=smart_core"
        )
        construction_upgrade = source.index(
            "frontend_acceptance_make mod.upgrade \\\n    MODULE=smart_construction_core"
        )
        fixture_probe = source.index(
            "[frontend.acceptance.ensure] product_base_keys"
        )
        self.assertLess(fresh_check, smart_core_upgrade)
        self.assertLess(smart_core_upgrade, construction_upgrade)
        self.assertLess(construction_upgrade, fixture_probe)
        self.assertIn("CODEX_MODULES=smart_core,smart_construction_core", source)
        for marker in (
            "smart_core.namespace_platform",
            "smart_construction_bundle.param_construction_bundle_product_key",
            "smart_construction_core.seed_dict_contract_type_out",
            "fresh acceptance module version drifted",
            "merge_construction_product_base_keys(env)",
            "env.cr.commit()",
        ):
            self.assertIn(marker, source)
        self.assertNotIn(
            '\nDB_NAME="$DB_NAME" bash scripts/ops/odoo_shell_exec.sh', source
        )
        adapter = (ROOT / "scripts/common/frontend_acceptance_make_identity.sh").read_text(
            encoding="utf-8"
        )
        required = (
            '"PROJECT=$COMPOSE_PROJECT_NAME"',
            '"COMPOSE_PROJECT_NAME=$COMPOSE_PROJECT_NAME"',
            '"ENV_FILE=$ENV_FILE"',
            '"DB_USER=$DB_USER"',
            '"DB_PASSWORD=$DB_PASSWORD"',
            '"DB_NAME=$DB_NAME"',
            '"ODOO_DB=$DB_NAME"',
            '"ODOO_DBFILTER=$ODOO_DBFILTER"',
            '"DB_DATA=$DB_DATA"',
            '"REDIS_DATA=$REDIS_DATA"',
            '"ODOO_DATA=$ODOO_DATA"',
            '"LIST_DB=false"',
        )
        for item in required:
            self.assertIn(item, adapter)
        self.assertNotIn("make --no-print-directory -e", adapter)

    def test_clean_database_skips_persistent_upgrades_after_baseline_proof(self) -> None:
        source = ROOT / "scripts/test/frontend_acceptance_db_ensure.sh"
        for database_state, expected in (
            (
                "created",
                ["mod.install", "fresh-install-check", "shell", "shell"],
            ),
            (
                "exists-empty",
                ["mod.install", "fresh-install-check", "shell", "shell"],
            ),
            (
                "exists",
                ["mod.install", "mod.upgrade", "mod.upgrade", "shell", "shell"],
            ),
        ):
            with self.subTest(database_state=database_state), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                for relative in (
                    "scripts/common",
                    "scripts/ops",
                    "config/acceptance",
                ):
                    (root / relative).mkdir(parents=True, exist_ok=True)
                (root / "scripts/common/frontend_acceptance_guard.sh").write_text(
                    "guard_frontend_acceptance_scope() { :; }\n"
                    "acquire_frontend_acceptance_lock() { :; }\n",
                    encoding="utf-8",
                )
                (root / "scripts/common/env.sh").write_text("", encoding="utf-8")
                (root / "scripts/common/guard_prod.sh").write_text(
                    "guard_prod_forbid() { :; }\n",
                    encoding="utf-8",
                )
                (root / "config/acceptance/isolated_entry_identity.v1.env").write_text(
                    "SC_ENTRY_NAMESPACE=acceptance\n"
                    "SC_ENTRY_AUDIENCE=acceptance-audience\n"
                    "SC_ENTRY_SHARED_SECRET=acceptance-only\n"
                    "SC_ENTRY_ROUTE_VERSION=acceptance-version\n",
                    encoding="utf-8",
                )
                (root / "scripts/common/frontend_acceptance_make_identity.sh").write_text(
                    "frontend_acceptance_make() {\n"
                    "  if [[ \"$1\" == db.create ]]; then\n"
                    "    echo \"[db] ${DB_STATE}: ${DB_NAME}\"\n"
                    "    return\n"
                    "  fi\n"
                    "  if [[ \"$1\" == mod.install ]]; then\n"
                    "    echo mod.install >> \"$CALLS\"\n"
                    "  elif [[ \"$1\" == mod.upgrade ]]; then\n"
                    "    echo mod.upgrade >> \"$CALLS\"\n"
                    "  fi\n"
                    "}\n",
                    encoding="utf-8",
                )
                (root / "scripts/ops/odoo_shell_exec.sh").write_text(
                    "body=\"$(cat)\"\n"
                    "if grep -Fq '[frontend.acceptance.fresh-install]' <<<\"$body\"; then\n"
                    "  echo fresh-install-check >> \"$CALLS\"\n"
                    "else\n"
                    "  echo shell >> \"$CALLS\"\n"
                    "fi\n",
                    encoding="utf-8",
                )
                calls = root / "calls"
                result = subprocess.run(
                    ["bash", str(source)],
                    cwd=root,
                    env={
                        **os.environ,
                        "ROOT_DIR": str(root),
                        "DB_NAME": "sc_frontend_acceptance",
                        "SC_ENVIRONMENT": "acceptance",
                        "SC_ALLOW_DEMO_DATA": "1",
                        "DB_STATE": database_state,
                        "CALLS": str(calls),
                    },
                    text=True,
                    capture_output=True,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(calls.read_text(encoding="utf-8").splitlines(), expected)

    def test_release_acceptance_database_reuse_is_executable(self) -> None:
        source = ROOT / "scripts/dev/frontend_release_acceptance_database.sh"
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            capture = root / "calls"
            fake_make = root / "make"
            fake_make.write_text(
                "#!/bin/sh\n"
                "printf '%s\\n' \"$*\" >> \"$CAPTURE\"\n"
                "exit \"${MAKE_STATUS:-0}\"\n",
                encoding="utf-8",
            )
            fake_make.chmod(0o755)
            environment = {
                **os.environ,
                "PATH": f"{root}:{os.environ['PATH']}",
                "CAPTURE": str(capture),
            }
            for reuse, make_status, expected_status, expected_calls in (
                ("1", "0", 0, []),
                ("0", "0", 0, ["--no-print-directory db.frontend.acceptance.ensure"]),
                ("invalid", "0", 2, []),
                ("0", "23", 23, ["--no-print-directory db.frontend.acceptance.ensure"]),
            ):
                with self.subTest(reuse=reuse, make_status=make_status):
                    capture.unlink(missing_ok=True)
                    result = subprocess.run(
                        ["bash", str(source)],
                        cwd=root,
                        env={
                            **environment,
                            "SC_REUSE_RELEASE_PERFORMANCE": reuse,
                            "MAKE_STATUS": make_status,
                        },
                        text=True,
                        capture_output=True,
                    )
                    self.assertEqual(result.returncode, expected_status, result.stderr)
                    actual_calls = (
                        capture.read_text(encoding="utf-8").splitlines()
                        if capture.exists()
                        else []
                    )
                    self.assertEqual(actual_calls, expected_calls)
                    if reuse == "1":
                        self.assertIn(
                            "REUSE performance-prepared acceptance database",
                            result.stdout,
                        )

    def test_unknown_database_create_result_fails_closed(self) -> None:
        source = ROOT / "scripts/test/frontend_acceptance_db_ensure.sh"
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            for relative in ("scripts/common", "config/acceptance"):
                (root / relative).mkdir(parents=True, exist_ok=True)
            (root / "scripts/common/frontend_acceptance_guard.sh").write_text(
                "guard_frontend_acceptance_scope() { :; }\n"
                "acquire_frontend_acceptance_lock() { :; }\n",
                encoding="utf-8",
            )
            (root / "scripts/common/env.sh").write_text("", encoding="utf-8")
            (root / "scripts/common/guard_prod.sh").write_text(
                "guard_prod_forbid() { :; }\n",
                encoding="utf-8",
            )
            (root / "scripts/common/frontend_acceptance_make_identity.sh").write_text(
                "frontend_acceptance_make() { echo unexpected; }\n",
                encoding="utf-8",
            )
            (root / "config/acceptance/isolated_entry_identity.v1.env").write_text(
                "SC_ENTRY_NAMESPACE=acceptance\n"
                "SC_ENTRY_AUDIENCE=acceptance-audience\n"
                "SC_ENTRY_SHARED_SECRET=acceptance-only\n"
                "SC_ENTRY_ROUTE_VERSION=acceptance-version\n",
                encoding="utf-8",
            )
            result = subprocess.run(
                ["bash", str(source)],
                cwd=root,
                env={
                    **os.environ,
                    "ROOT_DIR": str(root),
                    "DB_NAME": "sc_frontend_acceptance",
                    "SC_ENVIRONMENT": "acceptance",
                    "SC_ALLOW_DEMO_DATA": "1",
                },
                text=True,
                capture_output=True,
            )
            self.assertEqual(result.returncode, 2, result.stderr)
            self.assertIn("unexpected db.create result", result.stderr)

    def test_database_create_failure_preserves_original_error(self) -> None:
        source = ROOT / "scripts/test/frontend_acceptance_db_ensure.sh"
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            for relative in ("scripts/common", "config/acceptance"):
                (root / relative).mkdir(parents=True, exist_ok=True)
            (root / "scripts/common/frontend_acceptance_guard.sh").write_text(
                "guard_frontend_acceptance_scope() { :; }\n"
                "acquire_frontend_acceptance_lock() { :; }\n",
                encoding="utf-8",
            )
            (root / "scripts/common/env.sh").write_text("", encoding="utf-8")
            (root / "scripts/common/guard_prod.sh").write_text(
                "guard_prod_forbid() { :; }\n",
                encoding="utf-8",
            )
            (root / "scripts/common/frontend_acceptance_make_identity.sh").write_text(
                "frontend_acceptance_make() {\n"
                "  printf 'database startup failed: original diagnostic\\n' >&2\n"
                "  return 17\n"
                "}\n",
                encoding="utf-8",
            )
            (root / "config/acceptance/isolated_entry_identity.v1.env").write_text(
                "SC_ENTRY_NAMESPACE=acceptance\n"
                "SC_ENTRY_AUDIENCE=acceptance-audience\n"
                "SC_ENTRY_SHARED_SECRET=acceptance-only\n"
                "SC_ENTRY_ROUTE_VERSION=acceptance-version\n",
                encoding="utf-8",
            )
            result = subprocess.run(
                ["bash", str(source)],
                cwd=root,
                env={
                    **os.environ,
                    "ROOT_DIR": str(root),
                    "DB_NAME": "sc_frontend_acceptance",
                    "SC_ENVIRONMENT": "acceptance",
                    "SC_ALLOW_DEMO_DATA": "1",
                },
                text=True,
                capture_output=True,
            )
            self.assertEqual(result.returncode, 17, result.stderr)
            self.assertIn("database startup failed: original diagnostic", result.stdout)
            self.assertIn("DENY db.create failed status=17", result.stderr)

    def test_db_create_distinguishes_empty_and_initialized_existing_databases(self) -> None:
        source = ROOT / "scripts/db/create.sh"
        for database_present, application_state, output in (
            ("0", "", "[db] created: sc_frontend_acceptance"),
            ("1", "empty", "[db] exists-empty: sc_frontend_acceptance"),
            ("1", "initialized", "[db] exists: sc_frontend_acceptance"),
        ):
            with self.subTest(
                database_present=database_present,
                application_state=application_state,
            ), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                common = root / "scripts/common"
                common.mkdir(parents=True)
                (common / "env.sh").write_text("", encoding="utf-8")
                (common / "compose.sh").write_text(
                    "compose_dev() {\n"
                    "  printf '%s\\n' \"$*\" >> \"$CALLS\"\n"
                    "  case \"$*\" in\n"
                    "    'ps db') return 0 ;;\n"
                    "    *'FROM pg_database'*) printf '%s\\n' \"$DB_PRESENT\" ;;\n"
                    "    *'to_regclass'*) printf '%s\\n' \"$APP_STATE\" ;;\n"
                    "    *'createdb'*) return 0 ;;\n"
                    "    *) return 2 ;;\n"
                    "  esac\n"
                    "}\n",
                    encoding="utf-8",
                )
                copied = root / "scripts/db/create.sh"
                copied.parent.mkdir(parents=True)
                copied.write_bytes(source.read_bytes())
                calls = root / "calls"
                result = subprocess.run(
                    ["bash", str(copied), "sc_frontend_acceptance"],
                    cwd=root,
                    env={
                        **os.environ,
                        "DB_USER": "odoo",
                        "DB_PRESENT": database_present,
                        "APP_STATE": application_state,
                        "CALLS": str(calls),
                    },
                    text=True,
                    capture_output=True,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn(output, result.stdout)

    def test_browser_login_failure_is_fail_fast_and_secret_free(self) -> None:
        source = (
            ROOT / "scripts/verify/frontend_delivery_hardening_browser.mjs"
        ).read_text(encoding="utf-8")
        login = source.split("async function login(", 1)[1].split(
            "async function logout(", 1
        )[0]
        self.assertIn("authenticateBrowserProbe(page, user", login)
        self.assertIn("authenticatedIntents.delete(page)", login)
        self.assertNotIn("sessionStorage", login)
        self.assertNotIn("postData()", login)

    def test_payment_create_sample_reset_respects_unsaved_guard(self) -> None:
        source = (ROOT / "scripts/verify/frontend_delivery_hardening_browser.mjs").read_text()
        helper = "async function returnPaymentCreateToList(" + source.split(
            "async function returnPaymentCreateToList(", 1
        )[1].split("\nasync function openMyWorkFromRoleHome(", 1)[0]
        harness = r"""
const assert = require('node:assert/strict');
const BASE_URL = 'http://fixture.invalid';
const READY_ACTION_LIST_SELECTOR = 'ready-list';
const listRoute = target => `/p/${encodeURIComponent(target.scene_key)}`;
const check = (condition, message) => { if (!condition) throw new Error(message); };
function fakePage({dirty = false, unexpected = false, duplicate = false, wrongRoute = false} = {}) {
  const events = [];
  let formVisible = true, listVisible = false, dialogVisible = false;
  const finish = () => { dialogVisible = false; formVisible = false; listVisible = true; };
  const list = {
    first() { return this; },
    or(other) { assert.equal(other, dialog); return {first: () => ({waitFor: async () => {
      assert.ok(listVisible || dialogVisible);
    }})}; },
    async waitFor() { assert.ok(listVisible); events.push('list-ready'); },
  };
  const dialog = {
    async isVisible() { return dialogVisible; },
    async count() { return 1; },
    async innerText() { return unexpected ? 'confirm delete record' : '当前修改尚未保存'; },
    getByRole(role, options) {
      assert.equal(role, 'button'); assert.equal(options.name, '放弃修改并离开'); assert.ok(options.exact);
      return {click: async () => { assert.ok(dialogVisible); events.push('confirm-discard'); finish(); }};
    },
    async waitFor(options) { assert.equal(options.state, 'hidden'); assert.ok(!dialogVisible); },
  };
  const form = {
    async count() { return duplicate ? 2 : 1; },
    locator(selector) {
      assert.equal(selector, '[data-form-secondary-action="return-list"]:visible');
      return {count: async () => 1, click: async () => {
        events.push('return-action');
        if (dirty) dialogVisible = true; else finish();
      }};
    },
    async waitFor(options) { assert.equal(options.state, 'hidden'); assert.ok(!formVisible); },
  };
  return {events,
    locator(selector) {
      if (selector === READY_ACTION_LIST_SELECTOR) return list;
      if (selector.includes('intent-confirmation')) return dialog;
      assert.ok(selector.includes('data-form-model="payment.request"'));
      assert.ok(selector.includes('data-form-action-id="881"'));
      assert.ok(!selector.includes('data-form-menu-id'));
      return form;
    },
    async waitForURL(predicate) {
      assert.ok(predicate(new URL(wrongRoute ? '/a/999' : '/p/entry.test.payment', BASE_URL)));
      assert.equal(predicate(new URL('/p/entry.other.payment', BASE_URL)), false);
      events.push('route-verified');
    },
  };
}
"""
        cases = r"""
(async () => {
  const target = {action_id: 881, menu_id: 560, scene_key: 'entry.test.payment'};
  const clean = fakePage();
  assert.deepEqual(await returnPaymentCreateToList(clean, target, 'clean'),
    {status: 'PASS', discarded_unsaved_form: false});
  assert.deepEqual(clean.events, ['return-action', 'route-verified', 'list-ready']);
  const dirty = fakePage({dirty: true});
  assert.deepEqual(await returnPaymentCreateToList(dirty, target, 'dirty'),
    {status: 'PASS', discarded_unsaved_form: true});
  assert.deepEqual(dirty.events, ['return-action', 'confirm-discard', 'route-verified', 'list-ready']);
  const unrelated = fakePage({dirty: true, unexpected: true});
  await assert.rejects(returnPaymentCreateToList(unrelated, target, 'unrelated'), /unexpected confirmation/);
  assert.deepEqual(unrelated.events, ['return-action']);
  await assert.rejects(returnPaymentCreateToList(fakePage({duplicate: true}), target, 'duplicate'), /not unique/);
  await assert.rejects(returnPaymentCreateToList(fakePage({wrongRoute: true}), target, 'wrong-route'));
  console.log('payment-create-reset PASS cases=5');
})().catch(error => { console.error(error); process.exitCode = 1; });
"""
        result = subprocess.run(["node", "-e", harness + helper + cases], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("PASS cases=5", result.stdout)
        self.assertNotIn("pushState", helper)
        self.assertNotIn("page.goto", helper)
        self.assertIn("form_open_final_reset", source)
        loop = source.split("performanceReport.form_open_resets = [];", 1)[1].split(
            "const switchSamples = [];", 1
        )[0]
        reset = loop.index("returnPaymentCreateToList(")
        measured = loop.index("await measurePaymentCreateInteraction(")
        sample = loop.index("formSamples.push(sample.click_to_editable_ms)")
        self.assertLess(reset, measured)
        self.assertLess(measured, sample)
        self.assertNotIn("navigateSpa(", loop)

    def test_delivery_hardening_payment_create_uses_product_list_path(self) -> None:
        source = (
            ROOT / "scripts/verify/frontend_delivery_hardening_browser.mjs"
        ).read_text(encoding="utf-8")
        helper = source.split(
            "async function openPaymentCreateFromList(", 1
        )[1].split("\n}\n", 1)[0]
        self.assertIn('[data-product-page-mode="list"] [data-list-status]:visible', helper)
        self.assertIn(
            '[data-product-page-mode="list"][data-semantic-component="ActionView"][data-collection-state]:visible',
            helper,
        )
        self.assertIn("active payment action view identity is not unique", helper)
        self.assertIn("const create = actionViewSurface.getByRole", helper)
        self.assertIn("name: '新建', exact: true", helper)
        selector = source.split("function paymentCreateSelector(", 1)[1].split("\n}\n", 1)[0]
        self.assertIn('data-form-model="payment.request"', selector)
        self.assertIn('data-form-record="new"', selector)
        self.assertIn('data-form-action-id="${target.action_id}"', selector)
        self.assertNotIn('data-form-menu-id="${target.menu_id}"', selector)
        self.assertIn('page.locator(`${paymentCreateSelector(target)}:visible`)', helper)
        self.assertIn('payment create form identity is not unique', helper)
        self.assertNotIn("page.waitForURL((url) => /\\/payment\\.request\\/new$/.test(url.pathname)", helper)
        self.assertNotIn("新建付款申请", source)

    def test_delivery_hardening_company_switch_uses_visible_context_authority(self) -> None:
        source = (
            ROOT / "scripts/verify/frontend_delivery_hardening_browser.mjs"
        ).read_text(encoding="utf-8")
        helper = source.split("async function selectCompany(", 1)[1].split(
            "async function navigateSpa(", 1
        )[0]
        self.assertIn('data-semantic-component="WorkspaceContextIndicator"', helper)
        self.assertIn("workspace context indicator identity is not unique", helper)
        self.assertIn("name: /^切换公司：/", helper)
        self.assertIn("company switch trigger identity is not unique", helper)
        self.assertIn("requestCompanyId === expectedCompanyId", helper)
        self.assertIn("name: `切换公司：${label}`, exact: true", helper)

    def test_isolated_performance_is_loaded_before_functional_journeys(self) -> None:
        source = (ROOT / 'scripts/verify/frontend_delivery_hardening_browser.mjs').read_text()
        start = source.index('    if (SKIP_PERF) {')
        self.assertLess(start, source.index("report.journeys.J09 ="))
        program = r"""
const assert = require('node:assert/strict');
const source = require('node:fs').readFileSync('scripts/verify/frontend_delivery_hardening_browser.mjs', 'utf8');
const block = source.split('    if (SKIP_PERF) {')[1].split('    }')[0];
const load = new Function('fs', 'path', 'OUT', 'process', 'check', 'performanceReport', block);
const good = {schema_version:'frontend-performance/v2', git_sha:'exact-head', result:'PASS', scenarios:{login:{median_ms:100}}};
for (const value of [good, {...good, git_sha:'old-head'}, {...good, result:'FAIL'}, {...good, schema_version:'old'}]) {
  const report = {scenarios:{}};
  const run = () => load({existsSync:()=>true, readFileSync:()=>JSON.stringify(value)}, {join:()=> 'performance.json'}, '.', {env:{GIT_SHA:'exact-head'}}, (ok,message)=>assert.ok(ok,message), report);
  if (value === good) { run(); assert.deepEqual(report, good); }
  else assert.throws(run);
}
"""
        subprocess.run(['node', '-e', program], cwd=ROOT, check=True, capture_output=True, text=True)

    def test_canonical_submit_waits_for_actionability_without_submitting(self) -> None:
        program = r"""
const assert = require('node:assert/strict');
const fs = require('node:fs');
const source = fs.readFileSync('scripts/verify/frontend_delivery_hardening_browser.mjs', 'utf8');
const helper = 'async function canonicalSubmitAction(' + source.split('async function canonicalSubmitAction(')[1].split('function median(')[0];
const check = (ok, message) => assert.ok(ok, message);
const continueDeferredRecordForm = async () => {};
const canonical = eval('(' + helper.trim() + ')');
(async () => {
  for (const stuck of [false, true]) {
    let waited = false;
    const button = {
      count: async () => 1, first: () => button, isVisible: async () => true,
      evaluateAll: async () => [],
      click: async options => {
        assert.deepEqual(options, {trial: true, timeout: 45000});
        if (stuck) throw new Error('action remained disabled');
        waited = true;
      },
      evaluate: async () => {
        assert.equal(waited, true, 'DOM evidence must follow actionability');
        return {backendIdentity: 'submit', text: 'Submit', allowed: 'true', enabled: 'true', visibleProfiles: ['readonly'], disabled: false};
      },
    };
    const page = {locator: () => button};
    const evidence = {rules: [{backendIdentity: 'submit', label: 'Submit'}]};
    if (stuck) await assert.rejects(canonical(page, 'test', evidence), /action remained disabled/);
    else assert.equal(await canonical(page, 'test', evidence), button);
  }
})().catch(error => { console.error(error); process.exit(1); });
"""
        subprocess.run(['node', '-e', program], cwd=ROOT, check=True, capture_output=True, text=True)

    def test_company_switch_failure_keeps_diagnostic_with_synchronous_request_json(self) -> None:
        program = r"""
const assert = require('node:assert/strict');
const fs = require('node:fs');
const source = fs.readFileSync('scripts/verify/frontend_delivery_hardening_browser.mjs', 'utf8');
const helper = 'async function selectCompany(' + source.split('async function selectCompany(')[1].split('async function navigateSpa(')[0];
const check = (ok, message) => assert.ok(ok, message);
const TARGETS = {companies: {a: 1, b: 2}};
const select = eval('(' + helper.trim() + ')');
(async () => {
  for (const invalidJson of [false, true]) {
    const locator = {
      waitFor: async ({state}) => { if (state === 'hidden') throw new Error('panel still open'); },
      count: async () => 1, click: async () => {}, getAttribute: async () => null,
      getByRole: () => locator, locator: () => locator, filter: () => locator, first: () => locator,
      allInnerTexts: async () => ['initialization contract gap'], evaluateAll: async () => ['FE Company B'],
    };
    const page = {
      locator: () => locator, getByRole: () => locator, url: () => 'http://example.test/',
      waitForResponse: async () => ({ok: () => true, status: () => 200,
        request: () => ({postDataJSON: () => {
          if (invalidJson) throw new Error('invalid JSON');
          return {intent: 'system.init', context: {company_id: 2}};
        }}), json: async () => ({data: {private_product_data: 'must-not-leak'}}),
      }),
    };
    await assert.rejects(select(page, 'FE Company B'), error => {
      assert.match(error.message, /panel still open/);
      assert.match(error.message, /initialization contract gap/);
      assert.doesNotMatch(error.message, /must-not-leak|catch is not a function/);
      if (!invalidJson) assert.match(error.message, /"company_id":2/);
      return true;
    });
  }
})().catch(error => { console.error(error); process.exit(1); });
"""
        subprocess.run(['node', '-e', program], cwd=ROOT, check=True, capture_output=True, text=True)

    def test_fixture_publishes_before_enablement_and_stops_on_publication_failure(self) -> None:
        # Execute the real shell orchestrator with transport and guards stubbed.
        source = ROOT / "scripts/test/frontend_productization_fixture.sh"
        for database, fail, expected in (
            ('sc_frontend_acceptance', False, ['snapshot', 'fixture']),
            ('sc_frontend_acceptance', True, ['snapshot']),
            ('sc_demo', False, ['fixture']),
        ):
            with self.subTest(database=database, fail=fail), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                common = root / 'scripts/common'
                common.mkdir(parents=True)
                (common / 'frontend_acceptance_guard.sh').write_text(
                    'guard_frontend_acceptance_scope() { :; }\nacquire_frontend_acceptance_lock() { :; }\n')
                (common / 'guard_prod.sh').write_text('guard_prod_forbid() { :; }\n')
                (common / 'env.sh').write_text('')
                ops = root / 'scripts/ops'
                ops.mkdir()
                (ops / 'odoo_shell_exec.sh').write_text(
                    'body=$(cat)\n'
                    'if [[ "$body" == snapshot-marker ]]; then\n'
                    '  echo snapshot >> "$CALLS"\n'
                    '  [[ "$FAIL_SNAPSHOT" != 1 ]] || exit 9\n'
                    'else echo fixture >> "$CALLS"; fi\n')
                tests = root / 'scripts/test'
                tests.mkdir()
                (tests / 'frontend_acceptance_release_snapshot.py').write_text('snapshot-marker')
                binaries = root / 'bin'
                binaries.mkdir()
                git = binaries / 'git'
                git.write_text('#!/bin/sh\nprintf "%040d\\n" 0\n')
                git.chmod(0o755)
                calls = root / 'calls'
                result = subprocess.run(['bash', str(source)], cwd=root, env={**os.environ,
                    'ROOT_DIR': str(root), 'DB_NAME': database, 'SC_ACCEPTANCE_FIXTURE_PASSWORD': 'synthetic-test',
                    'CALLS': str(calls), 'FAIL_SNAPSHOT': '1' if fail else '0',
                    'PATH': str(binaries) + os.pathsep + os.environ['PATH']}, capture_output=True, text=True)
                self.assertEqual(result.returncode, 9 if fail else 0, result.stderr)
                self.assertEqual(calls.read_text().splitlines(), expected)

    def test_release_probes_fixture_and_http_credentials_before_frontend(self) -> None:
        fixture = (ROOT / "scripts/test/frontend_productization_fixture.sh").read_text(
            encoding="utf-8"
        )
        self.assertIn('env["res.users"].sudo().authenticate(', fixture)
        self.assertIn("[acceptance.frontend.fixture.auth] PASS", fixture)
        self.assertNotIn("print(os.environ", fixture)

        source = (ROOT / "make/runtime_ops.mk").read_text(encoding="utf-8")
        for target, login_entry in (
            ("verify.frontend.page_identity.browser:", "acceptance.runtime.login_probe"),
            ("verify.frontend.delivery_hardening.release.browser:", "acceptance.runtime.login_probe"),
        ):
            block = source.rsplit(target, 1)[1].split("\n\n", 1)[0]
            backend = block.index("backend.acceptance.up")
            login_probe = block.index(login_entry)
            frontend = block.index("frontend.acceptance.up")
            cleanup = block.index("trap '")
            self.assertLess(cleanup, backend, target)
            self.assertLess(backend, login_probe, target)
            self.assertLess(login_probe, frontend, target)
            self.assertNotIn(
                "python3 scripts/verify/frontend_acceptance_login_probe.py",
                block,
            )
        page_identity_block = source.rsplit("verify.frontend.page_identity.browser:", 1)[1].split(
            "\n\n", 1
        )[0]
        self.assertIn(
            "frontend_acceptance_operation_entry.sh page-identity-runtime-ids",
            page_identity_block,
        )
        page_identity_runtime_line = next(
            line for line in page_identity_block.splitlines() if "runtime_output=" in line
        )
        self.assertNotIn("$(RUN_ENV)", page_identity_runtime_line)

    def test_release_performance_probe_uses_governed_acceptance_identity_only(self) -> None:
        runtime_make = (ROOT / "make/runtime_ops.mk").read_text(encoding="utf-8")
        target = runtime_make.split(
            "verify.frontend.delivery_hardening.release.performance_probe:", 1
        )[1].split("\n\n", 1)[0]
        self.assertIn(
            "frontend_acceptance_operation_entry.sh delivery-hardening-runtime-ids",
            target,
        )
        self.assertIn("DELIVERY_HARDENING_PERF_ONLY=1", target)
        self.assertNotIn("DELIVERY_HARDENING_SKIP_PERF=1", target)
        runtime_id_line = next(
            line for line in target.splitlines() if "target_output=" in line
        )
        self.assertNotIn("$(RUN_ENV)", runtime_id_line)

        for relative_path in (
            "scripts/dev/frontend_acceptance_runtime.sh",
            "scripts/dev/frontend_acceptance_operation_entry.sh",
        ):
            source = (ROOT / relative_path).read_text(encoding="utf-8")
            operation = source.split("delivery-hardening-runtime-ids)", 1)[1].split(
                ";;", 1
            )[0]
            self.assertIn("frontend_delivery_hardening_runtime_ids.py", operation)
            self.assertIn("ODOO_SHELL_RUN_ISOLATED=1", operation)

    def test_role_release_projection_scope_is_verified_after_collection(self) -> None:
        runtime_make = (ROOT / "make/runtime_ops.mk").read_text(encoding="utf-8")
        target = runtime_make.split(
            "verify.frontend.role_release_projection:", 1
        )[1].split("\n\n", 1)[0]
        self.assertIn('scope_status:"VERIFIED"', target)
        self.assertNotIn('scope_status:"NOT_VERIFIED"', target)

    def test_cost_code_browser_uses_only_its_precise_runtime_identity(self) -> None:
        general = (
            ROOT / "scripts/verify/frontend_page_identity_runtime_metadata.py"
        ).read_text(encoding="utf-8")
        self.assertIn("SC_ACCEPTANCE_RUNTIME_METADATA_SCOPE", general)
        self.assertIn('runtime_scope == "cost_code"', general)
        self.assertIn("FRONTEND_COST_CODE_TARGET", general)
        self.assertIn("business_fingerprint", general)

        makefile = (ROOT / "make/ci.mk").read_text(encoding="utf-8")
        target = makefile.split(
            "verify.frontend.cost_code.hierarchy.browser:", 1
        )[1].split("\n\n", 1)[0]
        self.assertIn(
            "SC_ACCEPTANCE_RUNTIME_METADATA_SCOPE=cost_code",
            target,
        )
        self.assertIn("page-identity-runtime-ids", target)
        self.assertIn("FRONTEND_COST_CODE_BEFORE", target)
        self.assertIn("FRONTEND_COST_CODE_AFTER", target)
        self.assertIn("business_fingerprint", target)
        page_identity = (
            ROOT / "make/runtime_ops.mk"
        ).read_text(encoding="utf-8").split(
            "verify.frontend.page_identity.browser:", 1
        )[1].split("\n\n", 1)[0]
        self.assertNotIn(
            "SC_ACCEPTANCE_RUNTIME_METADATA_SCOPE=cost_code",
            page_identity,
        )

    def test_release_delivery_browser_uses_governed_acceptance_identity_only(self) -> None:
        runtime_make = (ROOT / "make/runtime_ops.mk").read_text(encoding="utf-8")
        target = runtime_make.split(
            "verify.frontend.delivery_hardening.release.browser:", 1
        )[1].split("\n\n", 1)[0]

        self.assertIn(
            "frontend_acceptance_operation_entry.sh delivery-hardening-runtime-ids",
            target,
        )
        runtime_id_line = next(
            line for line in target.splitlines() if "target_output=" in line
        )
        self.assertNotIn("$(RUN_ENV)", runtime_id_line)

        for relative_path in (
            "scripts/dev/frontend_acceptance_runtime.sh",
            "scripts/dev/frontend_acceptance_operation_entry.sh",
        ):
            source = (ROOT / relative_path).read_text(encoding="utf-8")
            operation = source.split("page-identity-runtime-ids)", 1)[1].split(
                ";;", 1
            )[0]
            self.assertIn("frontend_page_identity_runtime_metadata.py", operation)
            self.assertIn("ODOO_SHELL_RUN_ISOLATED=1", operation)

    def test_delivery_hardening_starts_backend_before_snapshot_and_runtime_ids(self) -> None:
        runtime_make = (ROOT / "make/runtime_ops.mk").read_text(encoding="utf-8")
        snapshot_target = runtime_make.split(
            "acceptance.frontend.release_snapshot:", 1
        )[1].split("\n\n", 1)[0]
        self.assertIn("set +e;", snapshot_target)
        self.assertLess(
            snapshot_target.index("set +e;"),
            snapshot_target.index("output="),
        )
        self.assertIn('test "$$status" -eq 0 || exit "$$status"', snapshot_target)
        for target_name, requires_snapshot in (
            ("verify.frontend.delivery_hardening.browser:", False),
            ("verify.frontend.delivery_hardening.release.performance_probe:", True),
            ("verify.frontend.delivery_hardening.release.browser:", True),
        ):
            block = runtime_make.rsplit(target_name, 1)[1].split("\n\n", 1)[0]
            fixture = block.index("acceptance.frontend.fixture")
            backend = block.index("backend.acceptance.up")
            runtime_ids = block.index("target_output=")
            self.assertLess(fixture, backend, target_name)
            self.assertLess(backend, runtime_ids, target_name)
            if requires_snapshot:
                snapshot = block.index("acceptance.frontend.release_snapshot")
                self.assertLess(backend, snapshot, target_name)
                self.assertLess(snapshot, runtime_ids, target_name)

    def test_my_work_approval_local_lane_uses_managed_5180_profile(self) -> None:
        runtime_make = (ROOT / "make/runtime_ops.mk").read_text(encoding="utf-8")
        block = runtime_make.split(
            "verify.frontend.my_work_approval.runtime:", 1
        )[1].split("\nverify.frontend.delivery_hardening.browser:", 1)[0]
        self.assertIn("standard-my-work-approval-runtime", block)
        self.assertIn("standard-my-work-approval-browser", block)
        local_browser = block.split(
            "verify.frontend.my_work_approval.browser:", 1
        )[1].split("\nelse", 1)[0]
        self.assertIn("acceptance.frontend.fixture", local_browser)
        self.assertIn("acceptance.runtime.contract_receipt", local_browser)
        self.assertLess(
            local_browser.index("acceptance.runtime.contract_receipt"),
            local_browser.index("acceptance.frontend.fixture"),
        )
        self.assertIn("SC_ACCEPTANCE_PRESERVE_RELEASE_SNAPSHOT=1", local_browser)
        self.assertNotIn("$(RUN_ENV)", local_browser)

        runtime = (ROOT / "scripts/dev/frontend_acceptance_runtime.sh").read_text(
            encoding="utf-8"
        )
        browser_operation = runtime.split(
            "standard-my-work-approval-browser)", 1
        )[1].split("        ;;", 1)[0]
        for token in (
            "candidate_identity_guard",
            "candidate_db_uuid_guard",
            "frontend_standard_preview.py\" identity",
            "frontend_my_work_approval_runtime_ids.py",
            "SC_ACCEPTANCE_EXPECTED_SHA",
            "SC_ACCEPTANCE_PREVIEW_BASE_SHA",
            "SC_ACCEPTANCE_TEST_SCRIPT_SHA",
            "validated_backend_product_revision",
            "frontend_my_work_approval_browser.mjs",
        ):
            self.assertIn(token, browser_operation)

        browser = (ROOT / "scripts/verify/frontend_my_work_approval_browser.mjs").read_text(
            encoding="utf-8"
        )
        self.assertIn("fixture_role_finance_reviewer", browser)
        self.assertIn("/api/runtime-version", browser)
        self.assertIn("runtimeVersion.source_revision === EXPECTED_SHA", browser)
        self.assertIn('data-product-page-mode="form"][data-state="ok"][data-form-model=', browser)
        self.assertIn('data-professional-workflow-component="statusbar"][data-workflow-current=', browser)
        self.assertIn("selectProjectContext", browser)
        self.assertIn('data-semantic-component="WorkspaceContextIndicator"', browser)
        self.assertIn("company switch system.init failed", browser)
        self.assertIn("approval page lost the authoritative money value", browser)
        self.assertIn("PASS_FROM_APPROVAL_PAGE", browser)
        self.assertIn("PASS_OPTIONAL_REASON_CANCELLED_THEN_CARRIED_ONCE", browser)
        self.assertIn("check(await rejectSubmit.isEnabled()", browser)
        self.assertIn("check(rejectRequestCount === 0", browser)
        self.assertIn("check(rejectRequestCount === 1", browser)
        self.assertIn("rejectRequestPayload?.params?.action_params?.reason", browser)
        self.assertIn("PASS_SAME_STEP_MOBILE_AND_EXPIRED_LINK", browser)
        self.assertIn("check(await detail.count() === 0", browser)
        self.assertIn("test_script_sha: SCRIPT_SHA", browser)
        self.assertIn("pending_inline_feedback", browser)
        self.assertIn(".intent-dialog .dialog-actions button:last-child", browser)
        self.assertIn("J07 confirmation focus did not enter", browser)
        self.assertIn("当前账号无权访问此内容，请返回已授权的工作区。", browser)
        self.assertNotIn('.financial-workspace[data-workspace-kind=', browser)
        runtime_ids = (
            ROOT / "scripts/verify/frontend_my_work_approval_runtime_ids.py"
        ).read_text(encoding="utf-8")
        self.assertIn(
            'payment_menu = "smart_construction_core.menu_sc_user_payment_apply"',
            runtime_ids,
        )
        self.assertIn('"project_id": int(project.id or 0)', runtime_ids)
        self.assertIn('"project_label": str(project.display_name or "")', runtime_ids)
        self.assertIn('"amount_display": amount_display', runtime_ids)
        self.assertIn('"companies": {"a": int(company_a.id), "b": int(company_b.id)}', runtime_ids)
        self.assertNotIn("menu_sc_user_payment_apply_acceptance", runtime_ids)
        login = browser.split("async function login(", 1)[1].split(
            "async function logout(", 1
        )[0]
        self.assertIn('input[autocomplete="username"]', login)
        self.assertIn('input[autocomplete="current-password"]', login)
        self.assertIn("await database.count()", login)
        self.assertNotIn("nth(2)", login)

        diagnostic = (ROOT / "scripts/verify/frontend_menu_navigation_diagnostic.py").read_text(
            encoding="utf-8"
        )
        for token in (
            "fe_user_config_admin",
            "fe_user_pm",
            "fe_user_project_a_member",
            "menu_sc_project_kanban",
            "surface_location",
            "published_in_runtime_nav",
        ):
            self.assertIn(token, diagnostic)

    def test_ci_starts_http_carrier_after_install_and_stops_after_first_browser_failure(self) -> None:
        operation = (
            ROOT / "scripts/dev/frontend_acceptance_operation_entry.sh"
        ).read_text(encoding="utf-8")
        db_ensure = operation.split("  db-ensure)", 1)[1].split("    ;;", 1)[0]
        infrastructure = db_ensure.index("compose_dev up -d --wait db redis")
        carrier = db_ensure.index("compose_dev create odoo", infrastructure)
        config = db_ensure.index("render_odoo_conf.py", carrier)
        install = db_ensure.index("frontend_acceptance_db_ensure.sh")
        pre_restart_identity = db_ensure.index(
            'validate_frozen_frontend_release_ci_resources "$ROOT_DIR" required',
            install,
        )
        healthy = db_ensure.index("compose_dev up -d --wait odoo", install)
        final_identity = db_ensure.index(
            'validate_frozen_frontend_release_ci_resources "$ROOT_DIR" required',
            healthy,
        )
        self.assertLess(infrastructure, carrier)
        self.assertLess(carrier, config)
        self.assertLess(config, install)
        self.assertLess(install, pre_restart_identity)
        self.assertLess(pre_restart_identity, healthy)
        self.assertLess(healthy, final_identity)
        self.assertNotIn("compose_dev restart odoo", db_ensure)

        runtime = (ROOT / "make/runtime_ops.mk").read_text(encoding="utf-8")
        audit = runtime.split("verify.frontend.release.audit:", 1)[1].split("\n\n", 1)[0]
        page = audit.index("verify.frontend.page_identity.browser")
        second_gate = audit.index('if [ "$$status" -eq 0 ]', page)
        delivery = audit.index("verify.frontend.delivery_hardening.release.browser")
        self.assertLess(page, second_gate)
        self.assertLess(second_gate, delivery)

    def test_make_adapter_derives_aliases_and_rejects_external_drift(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            capture = root / "make-args"
            fake_make = root / "make"
            fake_make.write_text(
                "#!/bin/sh\nprintf '%s\\n' \"$*\" >> \"$CAPTURE\"\n",
                encoding="utf-8",
            )
            fake_make.chmod(0o755)
            managed = {
                "COMPOSE_PROJECT_NAME": "sc-fe-release-123-1",
                "ENV_FILE": str(root / "acceptance.env"),
                "DB_USER": "odoo",
                "DB_PASSWORD": "secret",
                "DB_NAME": "sc_frontend_acceptance",
                "ODOO_DBFILTER": "^sc_frontend_acceptance$",
                "ODOO_PORT": "18082",
                "DB_DATA": "sc-fe-release-123-1-db-data",
                "REDIS_DATA": "sc-fe-release-123-1-redis-data",
                "ODOO_DATA": "sc-fe-release-123-1-odoo-data",
                "SC_ENVIRONMENT": "acceptance",
                "SC_ALLOW_DEMO_DATA": "1",
                "SC_ENTRY_NAMESPACE": "acceptance",
                "SC_ENTRY_AUDIENCE": "acceptance-audience",
                "SC_ENTRY_SHARED_SECRET": "acceptance-only",
                "SC_ENTRY_ROUTE_VERSION": "acceptance-version",
                "CAPTURE": str(capture),
                "PATH": f"{root}:{os.environ['PATH']}",
            }
            command = (
                f'source "{ROOT / "scripts/common/frontend_acceptance_make_identity.sh"}"; '
                "frontend_acceptance_make db.create; "
                "frontend_acceptance_make mod.install MODULE=smart_core"
            )
            clean_environment = dict(os.environ)
            clean_environment.pop("ODOO_DB", None)
            clean_environment.pop("LIST_DB", None)
            result = subprocess.run(
                ["/bin/bash", "-c", command], env={**clean_environment, **managed},
                text=True, capture_output=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            calls = capture.read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(calls), 2)
            for call in calls:
                self.assertIn("PROJECT=sc-fe-release-123-1", call)
                self.assertIn("DB_NAME=sc_frontend_acceptance", call)
                self.assertIn("ODOO_DB=sc_frontend_acceptance", call)
                self.assertIn("LIST_DB=false", call)
                self.assertIn("DB_DATA=sc-fe-release-123-1-db-data", call)
                self.assertIn("REDIS_DATA=sc-fe-release-123-1-redis-data", call)
                self.assertIn("ODOO_DATA=sc-fe-release-123-1-odoo-data", call)

            # Exercise real nested Make, whose included base assignments would
            # otherwise override exported shell variables in its recipe.
            makefile = root / "Makefile"
            makefile.write_text(
                "SC_ENTRY_SHARED_SECRET = unrelated-base\n"
                "SC_ENTRY_ROUTE_VERSION = unrelated-version\n"
                "outer:\n\t@$(MAKE) --no-print-directory inner\n"
                "inner:\n\t@test \"$(SC_ENTRY_SHARED_SECRET)\" = acceptance-only\n"
                "\t@test \"$(SC_ENTRY_ROUTE_VERSION)\" = acceptance-version\n"
            )
            real_env = {**clean_environment, **managed, "PATH": os.environ["PATH"]}
            real_command = (
                f'source "{ROOT / "scripts/common/frontend_acceptance_make_identity.sh"}"; '
                "frontend_acceptance_make outer"
            )
            nested = subprocess.run(["bash", "-c", real_command], cwd=root,
                                    env=real_env, capture_output=True, text=True)
            self.assertEqual(nested.returncode, 0, nested.stderr)

            for drift in ({"ODOO_DB": "foreign"}, {"LIST_DB": "0"}):
                capture.unlink(missing_ok=True)
                rejected = subprocess.run(
                    ["/bin/bash", "-c", command],
                    env={**clean_environment, **managed, **drift}, text=True, capture_output=True,
                )
                self.assertEqual(rejected.returncode, 2, rejected.stderr)
                self.assertFalse(capture.exists())


if __name__ == "__main__":
    unittest.main()
