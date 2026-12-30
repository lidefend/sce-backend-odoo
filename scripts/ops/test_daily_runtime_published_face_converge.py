#!/usr/bin/env python3
from __future__ import annotations

import importlib.util
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock


SCRIPT = Path(__file__).with_name("daily_runtime_published_face_converge.py")
SPEC = importlib.util.spec_from_file_location("daily_runtime_published_face_converge", SCRIPT)
assert SPEC and SPEC.loader
module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(module)

ROOT = Path(__file__).resolve().parents[2]
SHA = "a" * 40
OLD_SHA = "b" * 40
TREE_IDS = {"smart_core": "c" * 40}
PRODUCTS = ["construction.standard", "construction.preview"]
MODULES = ["smart_core"]
#: The ambiguity under test comes from the tracked declaration alone: it already
#: carries the rebuilt demo duty *and* the preserved historic source that share
#: the name ``sc_demo``.  The managed instance document still has to be
#: readable, because the resolver refuses an empty one rather than treating it
#: as "no customer duty"; these tests therefore read the same tracked synthetic
#: sample the other duty-identity tests use.
SYNTHETIC_INSTANCES = ROOT / "scripts/ops/synthetic_duty_instances.sample.json"


def synthetic_instances(_path: str) -> str:
    """Serve the tracked synthetic instance document for a managed read."""
    return SYNTHETIC_INSTANCES.read_text(encoding="utf-8")


def product(key: str, **overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "product_key": key,
        "snapshot_id": 40,
        "snapshot_version": f"daily-navigation-{key.split('.')[-1]}-{SHA[:12]}",
        "policy_released_menu_count": 90,
        "policy_preview_menu_count": 0,
        "snapshot_released_page_count": 90,
        "snapshot_preview_page_count": 0,
        "gate_page_count": 90,
    }
    payload.update(overrides)
    return payload


def evidence_payload(**overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "status": "PASS",
        "reason": "",
        "expected_sha": SHA,
        "head": SHA,
        "remote_root": module.REMOTE_ROOT,
        "product_keys": PRODUCTS,
        "products": [product(key) for key in PRODUCTS],
        "refreshes": {},
        "guard_status": "PASS",
        "modules": MODULES,
        "upgrade_mode": "run",
        "module_tree_ids": dict(TREE_IDS),
        "converge_returncode": 0,
        "converge_tail": "",
    }
    payload.update(overrides)
    if "refreshes" not in overrides:
        payload["refreshes"] = {
            str(row.get("product_key")): {
                "snapshot_id": int(row.get("snapshot_id") or 0),
                "policy_menu_count": int(row.get("policy_released_menu_count") or 0),
                "snapshot_menu_count": int(row.get("snapshot_released_page_count") or 0),
                "changed": True,
            }
            for row in payload["products"]
            if isinstance(row, dict) and row.get("product_key")
        }
    return payload


def evidence(**overrides: object) -> bytes:
    return (json.dumps(evidence_payload(**overrides)) + "\n").encode()


class DailyRuntimePublishedFaceConvergeTests(unittest.TestCase):
    def test_remote_converge_derives_empty_requested_scope_from_the_bound_duty(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "runtime"
            (root / "scripts" / "ops").mkdir(parents=True)
            (root / "config" / "ops").mkdir(parents=True)
            (root / "ops").mkdir()
            for name in (
                "daily_runtime_duty_identity.py",
                "daily_runtime_duty_payload.py",
                "daily_runtime_duty_edition_release.py",
            ):
                shutil.copy2(
                    ROOT / "scripts" / "ops" / name,
                    root / "scripts" / "ops" / name,
                )
            sample = json.loads(SYNTHETIC_INSTANCES.read_text(encoding="utf-8"))
            customer = sample["duties"][0]
            customer["edition"]["acceptance_login"] = "fixture_release_operator"
            declaration = {
                "schema": "daily.runtime.database_duties.v1",
                "ops_root": str(root / "ops"),
                "duties": [customer],
            }
            (root / "config" / "ops" / "daily_runtime_database_duties.v1.json").write_text(
                json.dumps(declaration, indent=2) + "\n",
                encoding="utf-8",
            )
            (root / "ops" / "sc-tenant-sample-dev.env").write_text(
                "COMPOSE_PROJECT_NAME=sc-tenant-sample-dev\n"
                "DB_USER=sc_tenant_sample_dev_app\n"
                "DB_NAME=sc_tenant_sample_dev\n"
                "DB_PASSWORD=synthetic-test-only\n",
                encoding="utf-8",
            )
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            subprocess.run(
                ["git", "config", "user.name", "Test"],
                cwd=root,
                check=True,
            )
            subprocess.run(
                ["git", "config", "user.email", "test@example.invalid"],
                cwd=root,
                check=True,
            )
            subprocess.run(["git", "add", "."], cwd=root, check=True)
            subprocess.run(
                ["git", "commit", "-q", "-m", "fixture"],
                cwd=root,
                check=True,
            )
            expected_sha = subprocess.check_output(
                ["git", "rev-parse", "HEAD"],
                cwd=root,
                text=True,
            ).strip()
            fake_bin = Path(directory) / "bin"
            fake_bin.mkdir()
            capture = Path(directory) / "make-capture.json"
            fake_make = fake_bin / "make"
            fake_make.write_text(
                f"#!{sys.executable}\n"
                "import json, os, sys\n"
                "capture = os.environ['TEST_CAPTURE']\n"
                "with open(capture, 'w', encoding='utf-8') as handle:\n"
                "    json.dump({'argv': sys.argv[1:], "
                "'env': {key: os.environ.get(key, '') for key in "
                "('DB_NAME','PRODUCT_MENU_CATALOG_PRODUCT_KEYS',"
                "'DAILY_PRODUCT_NAVIGATION_DUTY')}}, handle)\n"
                "print(json.dumps({'status':'PASS',"
                "'product_key':'construction.standard','snapshot_id':1,"
                "'policy_menu_count':1,'snapshot_menu_count':1,'changed':True}))\n"
                "print(json.dumps({'status':'PASS','products':[{"
                "'product_key':'construction.standard','snapshot_id':1,"
                "'snapshot_version':'daily-navigation-fixture',"
                "'policy_released_menu_count':1,'policy_preview_menu_count':0,"
                "'snapshot_released_page_count':1,"
                "'snapshot_preview_page_count':0,'gate_page_count':1}]}))\n",
                encoding="utf-8",
            )
            fake_make.chmod(0o755)
            fixed_root = 'fixed_root = Path("/opt/projects/repos/sce-product-odoo")'
            self.assertIn(fixed_root, module.REMOTE_CONVERGE)
            source = module.REMOTE_CONVERGE.replace(
                fixed_root,
                f"fixed_root = Path({str(root)!r})",
            )
            command = [
                sys.executable,
                "-c",
                source,
                expected_sha,
                "dev",
                "",
                "sc_tenant_sample_dev",
                "fixture_release_operator",
                "",
                "",
                "",
                str(root),
                "customer_tenant_dev",
            ]
            environment = {
                **os.environ,
                "PATH": f"{fake_bin}:{os.environ.get('PATH', '')}",
                "TEST_CAPTURE": str(capture),
                "DAILY_PRODUCT_NAVIGATION_DUTY": "demo",
                "DAILY_PRODUCT_NAVIGATION_PRODUCT_KEYS": "construction.preview",
                "PRODUCT_MENU_CATALOG_PRODUCT_KEYS": "construction.preview",
            }
            completed = subprocess.run(
                command,
                cwd=root,
                env=environment,
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                check=False,
            )
            self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
            evidence = json.loads(completed.stdout.splitlines()[-1])
            self.assertEqual(evidence["status"], "PASS")
            self.assertEqual(
                evidence["product_keys"],
                ["construction.standard"],
            )
            captured = json.loads(capture.read_text(encoding="utf-8"))
            capture.unlink()
            wrong_principal = [
                "demo_full" if arg == "fixture_release_operator" else arg
                for arg in command
            ]
            rejected = subprocess.run(
                wrong_principal, cwd=root, env=environment, text=True, capture_output=True,
            )
            self.assertNotEqual(rejected.returncode, 0)
            self.assertEqual(
                json.loads(rejected.stdout.splitlines()[-1])["reason"],
                "DUTY_ACCEPTANCE_PRINCIPAL_MISMATCH",
            )
            self.assertFalse(capture.exists())
            self.assertEqual(
                captured["env"]["PRODUCT_MENU_CATALOG_PRODUCT_KEYS"],
                "construction.standard",
            )
            self.assertEqual(
                captured["env"]["DB_NAME"],
                "sc_tenant_sample_dev",
            )
            self.assertEqual(
                captured["env"]["DAILY_PRODUCT_NAVIGATION_DUTY"],
                "customer_tenant_dev",
            )
            self.assertIn(
                "DAILY_PRODUCT_NAVIGATION_DUTY=customer_tenant_dev",
                captured["argv"],
            )
            self.assertIn(
                "PRODUCT_MENU_CATALOG_PRODUCT_KEYS=construction.standard",
                captured["argv"],
            )

            def run_with_refresh_id(refresh_snapshot_id):
                refresh = (
                    "print(json.dumps({'status':'PASS',"
                    "'product_key':'construction.standard',"
                    "'snapshot_id':%d,'policy_menu_count':1,"
                    "'snapshot_menu_count':1,'changed':True}))\n"
                    % refresh_snapshot_id
                    if refresh_snapshot_id is not None
                    else ""
                )
                fake_make.write_text(
                    f"#!{sys.executable}\n"
                    "import json\n"
                    + refresh
                    + "print(json.dumps({'status':'PASS','products':[{"
                    "'product_key':'construction.standard','snapshot_id':1,"
                    "'snapshot_version':'daily-navigation-fixture',"
                    "'policy_released_menu_count':1,'policy_preview_menu_count':0,"
                    "'snapshot_released_page_count':1,"
                    "'snapshot_preview_page_count':0,'gate_page_count':1}]}))\n",
                    encoding="utf-8",
                )
                fake_make.chmod(0o755)
                return subprocess.run(
                    command,
                    cwd=root,
                    env=environment,
                    text=True,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    check=False,
                )

            missing_refresh = run_with_refresh_id(None)
            self.assertNotEqual(missing_refresh.returncode, 0)
            missing_payload = json.loads(
                missing_refresh.stdout.splitlines()[-1]
            )
            self.assertEqual(missing_payload["status"], "FAIL")
            self.assertEqual(
                missing_payload["reason"],
                "PUBLISHED_FACE_SCOPE_DRIFT",
            )

            mismatched_refresh = run_with_refresh_id(999)
            self.assertNotEqual(mismatched_refresh.returncode, 0)
            mismatch_payload = json.loads(
                mismatched_refresh.stdout.splitlines()[-1]
            )
            self.assertEqual(mismatch_payload["status"], "FAIL")
            self.assertEqual(
                mismatch_payload["reason"],
                "PUBLISHED_FACE_SCOPE_DRIFT",
            )

    def test_snapshot_and_guard_make_rules_use_the_bound_customer_identity(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as directory:
            fake_bin = Path(directory) / "bin"
            fake_bin.mkdir()
            capture = Path(directory) / "python-calls.jsonl"
            python = fake_bin / "python3"
            python.write_text(
                f"#!{sys.executable}\n"
                "import json, os, sys\n"
                "with open(os.environ['TEST_CAPTURE'], 'a', encoding='utf-8') as handle:\n"
                "    handle.write(json.dumps(sys.argv[1:]) + '\\n')\n",
                encoding="utf-8",
            )
            python.chmod(0o755)
            environment = {
                **os.environ,
                "PATH": f"{fake_bin}:{os.environ.get('PATH', '')}",
                "TEST_CAPTURE": str(capture),
                "DAILY_PRODUCT_NAVIGATION_DUTY": "demo",
                "DAILY_PRODUCT_NAVIGATION_PRODUCT_KEYS": "construction.preview",
                "PRODUCT_MENU_CATALOG_PRODUCT_KEYS": "construction.preview",
                "CONFIRM_DAILY_PRODUCT_NAVIGATION_SNAPSHOT":
                    "RELEASE_EXACT_DAILY_PRODUCT_NAVIGATION",
            }
            make = shutil.which("make")
            self.assertIsNotNone(make)
            snapshot = subprocess.run(
                [
                    make,
                    "--no-print-directory",
                    "-o",
                    "guard.prod.forbid",
                    "release.daily_product_navigation.snapshot",
                    "ENV=dev",
                    "DB_NAME=sc_tenant_sample_dev",
                    "DAILY_PRODUCT_NAVIGATION_DUTY=customer_tenant_dev",
                    "DAILY_PRODUCT_NAVIGATION_PRODUCT_KEY=construction.standard",
                ],
                cwd=ROOT,
                env=environment,
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                check=False,
            )
            self.assertEqual(snapshot.returncode, 0, snapshot.stderr)
            calls = [
                json.loads(line)
                for line in capture.read_text(encoding="utf-8").splitlines()
            ]
            publish = next(
                call
                for call in calls
                if "daily_runtime_duty_edition_release.py" in " ".join(call)
            )
            self.assertIn("publish", publish)
            self.assertIn("customer_tenant_dev", publish)
            self.assertIn("construction.standard", publish)

            guard = subprocess.run(
                [
                    make,
                    "--no-print-directory",
                    "-o",
                    "guard.prod.forbid",
                    "-o",
                    "verify.product_menu_release_gate.contract.unit",
                    "-o",
                    "verify.daily.published_face.target.unit",
                    "verify.daily_dev.product_menu_release_gate.guard",
                    "DB_NAME=sc_tenant_sample_dev",
                    "DAILY_PRODUCT_NAVIGATION_DUTY=customer_tenant_dev",
                    "PRODUCT_MENU_CATALOG_PRODUCT_KEYS=construction.standard",
                    "PRODUCT_MENU_CATALOG_FULL_PRODUCT_LOGIN=fixture_release_operator",
                ],
                cwd=ROOT,
                env=environment,
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                check=False,
            )
            self.assertEqual(guard.returncode, 0, guard.stderr)
            calls = [
                json.loads(line)
                for line in capture.read_text(encoding="utf-8").splitlines()
            ]
            shell = next(
                call
                for call in calls
                if call
                and call[0] == "scripts/ops/daily_runtime_duty_odoo_shell.py"
            )
            self.assertEqual(
                shell[shell.index("--duty") + 1],
                "customer_tenant_dev",
            )
            self.assertEqual(
                shell[shell.index("--database") + 1],
                "sc_tenant_sample_dev",
            )
            self.assertIn(
                "PRODUCT_MENU_CATALOG_PRODUCT_KEYS=construction.standard",
                shell,
            )
            capture.unlink()
            refresh = subprocess.run(
                [
                    make,
                    "--no-print-directory",
                    "-o",
                    "guard.prod.forbid",
                    "release.daily_product_navigation.refresh",
                    "ENV=dev",
                    "DB_NAME=sc_tenant_sample_dev",
                    "DAILY_PRODUCT_NAVIGATION_DUTY=customer_tenant_dev",
                    "PRODUCT_MENU_CATALOG_PRODUCT_KEYS=construction.standard",
                ],
                cwd=ROOT,
                env=environment,
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                check=False,
            )
            self.assertEqual(refresh.returncode, 0, refresh.stderr)
            refresh_calls = [
                json.loads(line)
                for line in capture.read_text(encoding="utf-8").splitlines()
            ]
            publish = [
                call
                for call in refresh_calls
                if "daily_runtime_duty_edition_release.py" in " ".join(call)
            ]
            self.assertEqual(len(publish), 1)
            self.assertIn("construction.standard", publish[0])

            capture.unlink()
            empty_scope = subprocess.run(
                [
                    make,
                    "--no-print-directory",
                    "-o",
                    "guard.prod.forbid",
                    "release.daily_product_navigation.refresh",
                    "ENV=dev",
                    "DB_NAME=sc_tenant_sample_dev",
                    "DAILY_PRODUCT_NAVIGATION_DUTY=customer_tenant_dev",
                    "PRODUCT_MENU_CATALOG_PRODUCT_KEYS=",
                ],
                cwd=ROOT,
                env=environment,
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                check=False,
            )
            self.assertNotEqual(empty_scope.returncode, 0)
            self.assertIn(
                "requires the duty's declared product scope",
                empty_scope.stderr,
            )
            if capture.exists():
                empty_calls = [
                    json.loads(line)
                    for line in capture.read_text(encoding="utf-8").splitlines()
                ]
                self.assertFalse(
                    any(
                        "daily_runtime_duty_edition_release.py" in " ".join(call)
                        for call in empty_calls
                    )
                )

    def test_snapshot_make_rule_refuses_a_database_owned_by_another_duty(
        self,
    ) -> None:
        make = shutil.which("make")
        self.assertIsNotNone(make)
        completed = subprocess.run(
            [
                make,
                "--no-print-directory",
                "-o",
                "guard.prod.forbid",
                "release.daily_product_navigation.snapshot",
                "ENV=dev",
                "DB_NAME=sc_demo",
                "DAILY_PRODUCT_NAVIGATION_DUTY=customer_tenant_dev",
                "DAILY_PRODUCT_NAVIGATION_PRODUCT_KEY=construction.standard",
            ],
            cwd=ROOT,
            env={
                **os.environ,
                "SC_DAILY_RUNTIME_DUTY_INSTANCES": str(SYNTHETIC_INSTANCES),
                "CONFIRM_DAILY_PRODUCT_NAVIGATION_SNAPSHOT":
                    "RELEASE_EXACT_DAILY_PRODUCT_NAVIGATION",
            },
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
        )
        self.assertNotEqual(completed.returncode, 0)
        self.assertIn(
            "database sc_demo does not belong to duty customer_tenant_dev",
            completed.stdout + completed.stderr,
        )

    def test_preflight_requires_confirmation(self) -> None:
        with mock.patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(module.ConvergeError, "confirmation"):
                module.preflight(
                    SHA, "sc-root", "fixture_release_operator", PRODUCTS, MODULES
                )

    def test_preflight_rejects_unbound_inputs(self) -> None:
        with mock.patch.dict(
            os.environ, {"CONFIRM_DAILY_RUNTIME_PUBLISHED_FACE": module.CONFIRMATION}
        ):
            with self.assertRaisesRegex(module.ConvergeError, "commit SHA"):
                module.preflight(
                    "HEAD", "sc-root", "fixture_release_operator", PRODUCTS, MODULES
                )
            with self.assertRaisesRegex(module.ConvergeError, "host alias"):
                module.preflight(
                    SHA,
                    "sc-root; rm -rf /",
                    "fixture_release_operator",
                    PRODUCTS,
                    MODULES,
                )
            with self.assertRaisesRegex(module.ConvergeError, "principal"):
                module.preflight(
                    SHA,
                    "sc-root",
                    "fixture_release_operator; whoami",
                    PRODUCTS,
                    MODULES,
                )
            module.preflight(
                SHA, "sc-root", "fixture_release_operator", [], MODULES
            )
            with self.assertRaisesRegex(module.ConvergeError, "product keys"):
                module.preflight(
                    SHA,
                    "sc-root",
                    "fixture_release_operator",
                    ["../../etc/passwd"],
                    MODULES,
                )
            with self.assertRaisesRegex(module.ConvergeError, "module name list"):
                module.preflight(
                    SHA,
                    "sc-root",
                    "fixture_release_operator",
                    PRODUCTS,
                    ["smart_core; rm -rf /"],
                )

    def test_product_keys_reject_duplicates_and_invalid_keys(self) -> None:
        with self.assertRaisesRegex(module.ConvergeError, "unique"):
            module.parse_product_keys("construction.standard,construction.standard")
        with self.assertRaisesRegex(module.ConvergeError, "product key list"):
            module.parse_product_keys("construction.standard,../../etc/passwd")
        with self.assertRaisesRegex(module.ConvergeError, "product key list"):
            module.parse_product_keys("")

    def test_modules_reject_duplicates_and_invalid_names(self) -> None:
        with self.assertRaisesRegex(module.ConvergeError, "unique"):
            module.parse_modules("smart_core,smart_core")
        with self.assertRaisesRegex(module.ConvergeError, "module name list"):
            module.parse_modules("smart_core,../../etc/passwd")
        self.assertEqual(module.parse_modules(""), [])
        self.assertEqual(module.parse_modules("smart_core"), ["smart_core"])

    def test_remote_command_binds_exact_revision_and_declared_scope(self) -> None:
        command = module.remote_command(
            SHA,
            "dev",
            ".env.dev",
            "sc_demo",
            "fixture_release_operator",
            PRODUCTS,
            MODULES,
            dict(TREE_IDS),
            "demo",
        )
        self.assertEqual(
            shlex.split(command),
            [
                "python3",
                "-c",
                module.REMOTE_CONVERGE,
                SHA,
                "dev",
                ".env.dev",
                "sc_demo",
                "fixture_release_operator",
                ",".join(PRODUCTS),
                ",".join(MODULES),
                "smart_core=" + TREE_IDS["smart_core"],
                module.REMOTE_ROOT,
                "demo",
            ],
        )

    def test_remote_command_declares_no_reuse_without_a_hint(self) -> None:
        command = module.remote_command(
            SHA,
            "dev",
            ".env.dev",
            "sc_demo",
            "fixture_release_operator",
            PRODUCTS,
            MODULES,
            {},
            "demo",
        )
        self.assertEqual(shlex.split(command)[-3], "")

    def test_converge_requires_the_upgrade_mode_when_modules_are_declared(self) -> None:
        incomplete = dict(evidence_payload())
        incomplete.pop("upgrade_mode")
        with self.assertRaisesRegex(module.ConvergeError, "declared scope"):
            self._converge((json.dumps(incomplete) + "\n").encode())

    def test_converge_rejects_an_unproven_reuse_claim(self) -> None:
        # A remote that skips the upgrade must prove it against the tree identity
        # the caller declared; a different tree is an unproven claim.
        claim = evidence(upgrade_mode="reused", module_tree_ids={"smart_core": "d" * 40})
        with self.assertRaisesRegex(module.ConvergeError, "unproven"):
            self._converge(claim, reuse_tree_ids=dict(TREE_IDS))
        honest = evidence(upgrade_mode="reused", module_tree_ids=dict(TREE_IDS))
        self.assertEqual(self._converge(honest, reuse_tree_ids=dict(TREE_IDS))["status"], "PASS")

    def test_reuse_hint_requires_an_exact_verified_match(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            report = Path(directory) / "published-face-converge.json"
            payload = {
                "status": "PASS",
                "guard_status": "PASS",
                "remote_root": module.REMOTE_ROOT,
                "database": "sc_demo",
                "upgrade_modules": list(MODULES),
                "module_tree_ids": dict(TREE_IDS),
            }
            report.write_text(json.dumps(payload), encoding="utf-8")
            self.assertEqual(module.reuse_hint(str(report), "sc_demo", MODULES, dict(TREE_IDS)), TREE_IDS)
            self.assertEqual(module.reuse_hint(str(report), "other_db", MODULES, dict(TREE_IDS)), {})
            self.assertEqual(module.reuse_hint(str(report), "sc_demo", [], dict(TREE_IDS)), {})
            self.assertEqual(module.reuse_hint(str(report), "sc_demo", MODULES, {"smart_core": "d" * 40}), {})
            self.assertEqual(module.reuse_hint(str(report), "sc_demo", MODULES, None), {})
            payload["status"] = "FAIL"
            report.write_text(json.dumps(payload), encoding="utf-8")
            self.assertEqual(module.reuse_hint(str(report), "sc_demo", MODULES, dict(TREE_IDS)), {})
            self.assertEqual(module.reuse_hint(str(Path(directory) / "absent.json"), "sc_demo", MODULES, dict(TREE_IDS)), {})
        self.assertEqual(module.reuse_hint("", "sc_demo", [], {}), {})

    def test_module_tree_ids_binds_real_module_trees_or_refuses(self) -> None:
        head = subprocess.check_output(["git", "-C", str(ROOT), "rev-parse", "HEAD"], text=True).strip()
        self.assertEqual(module.module_tree_ids(ROOT, head, []), {})
        resolved = module.module_tree_ids(ROOT, head, ["smart_core"])
        self.assertIsNotNone(resolved)
        self.assertRegex(resolved["smart_core"], r"^[0-9a-f]{40}$")
        self.assertEqual(module.module_tree_ids(ROOT, head, ["smart_core", "absent_module_xyz"]), None)
        self.assertEqual(module.module_tree_ids(ROOT, "f" * 40, ["smart_core"]), None)

    def test_force_upgrade_ignores_a_matching_receipt(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            report = Path(directory) / "report.json"
            report.write_text(json.dumps(evidence_payload()), encoding="utf-8")
            captured = {}

            def fake_converge(*args, **kwargs):
                captured["reuse"] = args[9]
                captured["product_keys"] = list(args[6])
                return {"status": "PASS"}

            argv = [
                "daily_runtime_published_face_converge",
                "--expected-sha", SHA, "--ssh-host", "sc-root",
                "--login", "fixture_release_operator",
                "--report", str(report), "--repository", str(ROOT),
            ]
            binding = {
                "bound_by": "duty", "id": "demo", "duty": "demo", "database": "sc_demo",
                "database_role": "sc_demo_app", "dbfilter": "^sc_demo$",
                "data_purpose": "demo", "compose_project": "sc-demo-dev",
                "database_container": "sc-demo-dev-db-1", "database_volume": "sc_demo_db_data",
            }
            with mock.patch.dict(os.environ, {"CONFIRM_DAILY_RUNTIME_PUBLISHED_FACE": module.CONFIRMATION}), \
                    mock.patch.object(module, "bind_target", return_value=dict(binding)), \
                    mock.patch.object(module, "module_tree_ids", return_value=dict(TREE_IDS)), \
                    mock.patch.object(module, "reuse_hint", return_value=dict(TREE_IDS)), \
                    mock.patch.object(module, "declared_duty_modules", return_value=list(MODULES)), \
                    mock.patch.object(module, "run_governed_duty_upgrade", return_value={"status": "PASS"}), \
                    mock.patch.object(module, "converge", side_effect=fake_converge), \
                    mock.patch.object(sys, "argv", argv):
                self.assertEqual(module.main(), 0)
            self.assertEqual(captured["reuse"], TREE_IDS)
            self.assertEqual(captured["product_keys"], [])

            with mock.patch.dict(os.environ, {"CONFIRM_DAILY_RUNTIME_PUBLISHED_FACE": module.CONFIRMATION}), \
                    mock.patch.object(module, "bind_target", return_value=dict(binding)), \
                    mock.patch.object(module, "module_tree_ids", return_value=dict(TREE_IDS)), \
                    mock.patch.object(module, "reuse_hint", return_value=dict(TREE_IDS)), \
                    mock.patch.object(module, "declared_duty_modules", return_value=list(MODULES)), \
                    mock.patch.object(module, "run_governed_duty_upgrade", return_value={"status": "PASS"}), \
                    mock.patch.object(module, "converge", side_effect=fake_converge), \
                    mock.patch.object(sys, "argv", argv + ["--force-upgrade"]):
                self.assertEqual(module.main(), 0)
            self.assertEqual(captured["reuse"], {})

    def test_invalid_principal_cannot_start_standalone_upgrade(self) -> None:
        argv = [
            "daily_runtime_published_face_converge",
            "--expected-sha", SHA, "--ssh-host", "sc-root", "--login", " ",
            "--upgrade-modules", "smart_core", "--report", "not-written.json",
        ]
        with (
            mock.patch.dict(os.environ, {"CONFIRM_DAILY_RUNTIME_PUBLISHED_FACE": module.CONFIRMATION}),
            mock.patch.object(sys, "argv", argv),
            mock.patch.object(module, "bind_target") as bind,
            mock.patch.object(module, "run_governed_duty_upgrade") as upgrade,
        ):
            with self.assertRaisesRegex(module.ConvergeError, "must be a plain login"):
                module.main()
            bind.assert_not_called()
            upgrade.assert_not_called()

    def test_other_duty_principal_cannot_start_standalone_upgrade(self) -> None:
        argv = [
            "daily_runtime_published_face_converge",
            "--expected-sha", SHA, "--ssh-host", "sc-root", "--login", "other_full",
            "--duty", "demo", "--upgrade-modules", "smart_core", "--report", "not-written.json",
        ]
        with (
            mock.patch.dict(os.environ, {"CONFIRM_DAILY_RUNTIME_PUBLISHED_FACE": module.CONFIRMATION}),
            mock.patch.object(sys, "argv", argv),
            mock.patch.object(module, "bind_target", return_value={"duty": "demo"}),
            mock.patch.object(module, "module_tree_ids", return_value={}),
            mock.patch.object(module.duty_identity, "ssh_instances_reader", return_value=synthetic_instances),
            mock.patch.object(module, "run_governed_duty_upgrade") as upgrade,
            mock.patch.object(module, "converge") as converge,
        ):
            with self.assertRaisesRegex(module.ConvergeError, "not declared for the selected duty"):
                module.main()
            upgrade.assert_not_called()
            converge.assert_not_called()

    def test_main_lets_the_remote_duty_declaration_own_product_scope(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            report = Path(directory) / "report.json"
            captured = {}

            def fake_converge(*args, **kwargs):
                captured["product_keys"] = list(args[6])
                return {
                    "status": "PASS",
                    "product_keys": ["construction.standard"],
                }

            argv = [
                "daily_runtime_published_face_converge",
                "--expected-sha",
                SHA,
                "--ssh-host",
                "sc-root",
                "--duty",
                "customer_tenant_sample",
                "--login",
                "fixture_release_operator",
                "--report",
                str(report),
                "--repository",
                str(ROOT),
            ]
            binding = {
                "bound_by": "duty",
                "id": "customer_tenant_sample",
                "duty": "customer_tenant_sample",
                "database": "sc_tenant_sample_dev",
                "database_role": "sc_tenant_sample_dev_app",
                "dbfilter": "^sc_tenant_sample_dev$",
                "data_purpose": "customer",
                "compose_project": "sc-tenant-sample-dev",
                "database_container": "sc-tenant-sample-dev-db-1",
                "database_volume": "sc_tenant_sample_dev_db_data",
            }
            with mock.patch.dict(
                os.environ,
                {
                    "CONFIRM_DAILY_RUNTIME_PUBLISHED_FACE":
                        module.CONFIRMATION
                },
            ), mock.patch.object(
                module, "bind_target", return_value=dict(binding)
            ), mock.patch.object(
                module, "module_tree_ids", return_value={}
            ), mock.patch.object(
                module, "declared_duty_modules", return_value=list(MODULES)
            ), mock.patch.object(
                module, "converge", side_effect=fake_converge
            ), mock.patch.object(
                sys, "argv", argv
            ):
                self.assertEqual(module.main(), 0)
            self.assertEqual(captured["product_keys"], [])
            self.assertEqual(
                json.loads(report.read_text(encoding="utf-8"))["product_keys"],
                ["construction.standard"],
            )

    def test_a_bare_database_name_no_longer_binds_a_carrier(self) -> None:
        """``sc_demo`` names a rebuilt duty *and* a preserved source, so it stops.

        The refusal comes from the shipped declaration, not from a mock: this is
        the property the owner ruling of 2026-10-16 asked for, and a caller that
        passes only ``--database`` would otherwise converge whichever carrier the
        tool happened to look at first.
        """
        options = mock.Mock()
        options.duty = ""
        options.database = "sc_demo"
        options.ssh_host = "sc-root"
        with self.assertRaisesRegex(module.ConvergeError, "DUTY_IDENTITY_DATABASE_AMBIGUOUS:sc_demo"):
            module.bind_target(options, instances_reader=synthetic_instances)

    def test_the_entry_ships_no_bare_database_default(self) -> None:
        """The lane must not pre-answer the target question with a default.

        ``--duty`` alone has to be enough, and an empty ``--database`` must still
        bind through the declaration; a shipped ``sc_demo`` default would have
        kept the lane implicitly limited to the demo duty and made the answer
        look like the entry's rather than the operator's.
        """
        self.assertEqual(module.DEFAULT_DATABASE, "")
        options = mock.Mock()
        options.duty = "demo"
        options.database = ""
        options.ssh_host = "sc-root"
        binding = module.bind_target(options, instances_reader=synthetic_instances)
        self.assertEqual(binding["database"], "sc_demo")
        self.assertEqual(binding["compose_project"], "sc-demo-dev")

    def test_naming_the_duty_binds_the_demo_carrier(self) -> None:
        options = mock.Mock()
        options.duty = "demo"
        options.database = "sc_demo"
        options.ssh_host = "sc-root"
        binding = module.bind_target(options, instances_reader=synthetic_instances)
        self.assertEqual(binding["bound_by"], "duty")
        self.assertEqual(binding["database"], "sc_demo")
        self.assertEqual(binding["database_role"], "sc_demo_app")
        self.assertEqual(binding["database_container"], "sc-demo-dev-db-1")
        self.assertEqual(binding["database_volume"], "sc_demo_db_data")
        self.assertEqual(binding["compose_project"], "sc-demo-dev")
        self.assertEqual(binding["dbfilter"], "^sc_demo$")
        self.assertEqual(binding["data_purpose"], "demo")

    def test_naming_the_duty_may_not_name_another_database(self) -> None:
        options = mock.Mock()
        options.duty = "demo"
        options.database = "sc_tenant_sample_dev"
        options.ssh_host = "sc-root"
        with self.assertRaisesRegex(
            module.ConvergeError,
            "DUTY_IDENTITY_DATABASE_DISAGREES_WITH_DUTY:demo:sc_tenant_sample_dev:sc_demo",
        ):
            module.bind_target(options, instances_reader=synthetic_instances)

    def _converge(
        self,
        stdout: bytes,
        returncode: int = 0,
        reuse_tree_ids: dict[str, str] | None = None,
        binding: dict | None = None,
        product_keys: list[str] | None = None,
    ) -> dict[str, object]:
        completed = mock.Mock(returncode=returncode, stdout=stdout, stderr=b"")
        with mock.patch.dict(
            os.environ, {"CONFIRM_DAILY_RUNTIME_PUBLISHED_FACE": module.CONFIRMATION}
        ), mock.patch.object(module, "run", return_value=completed):
            return module.converge(
                SHA,
                "sc-root",
                "dev",
                ".env.dev",
                "sc_demo",
                "fixture_release_operator",
                PRODUCTS if product_keys is None else product_keys,
                MODULES,
                "demo", reuse_tree_ids, binding,
            )

    def test_converge_accepts_matching_evidence(self) -> None:
        result = self._converge(evidence())
        self.assertEqual(result["status"], "PASS")
        self.assertEqual(result["expected_sha"], SHA)

    def test_converge_accepts_the_remote_duty_declared_product_scope(self) -> None:
        standard = [product("construction.standard")]
        payload = evidence_payload(
            product_keys=["construction.standard"],
            products=standard,
        )
        result = self._converge(
            (json.dumps(payload) + "\n").encode(),
            product_keys=[],
        )
        self.assertEqual(result["product_keys"], ["construction.standard"])

    def test_converge_rejects_empty_remote_product_scope(self) -> None:
        payload = evidence_payload(product_keys=[], products=[])
        with self.assertRaisesRegex(module.ConvergeError, "product scope"):
            self._converge(
                (json.dumps(payload) + "\n").encode(),
                product_keys=[],
            )

    def test_converge_rejects_a_missing_refreshed_product(self) -> None:
        payload = evidence_payload()
        payload["refreshes"].pop("construction.preview")
        with self.assertRaisesRegex(
            module.ConvergeError,
            "refresh snapshot identity",
        ):
            self._converge((json.dumps(payload) + "\n").encode())

    def test_converge_rejects_a_refresh_snapshot_id_mismatch(self) -> None:
        payload = evidence_payload()
        payload["refreshes"]["construction.preview"]["snapshot_id"] = 999
        with self.assertRaisesRegex(
            module.ConvergeError,
            "refresh snapshot identity",
        ):
            self._converge((json.dumps(payload) + "\n").encode())

    def test_converge_rejects_face_scope_drift(self) -> None:
        drift = evidence(
            products=[
                product("construction.standard"),
                product("construction.preview", snapshot_released_page_count=89),
            ]
        )
        with self.assertRaisesRegex(module.ConvergeError, "declared scope"):
            self._converge(drift)

    def test_converge_accepts_the_declared_preview_caliber(self) -> None:
        # The locked P1 product definition declares construction.preview as the
        # released entries plus explicitly declared preview entries. The gate must
        # expose the effective sum; comparing it to the released count alone used
        # to reject a preview product that had converged correctly.
        preview = product(
            "construction.preview",
            policy_preview_menu_count=39,
            snapshot_preview_page_count=39,
            gate_page_count=129,
        )
        result = self._converge(evidence(products=[product("construction.standard"), preview]))
        self.assertEqual(result["status"], "PASS")

    def test_converge_rejects_a_gate_that_ignores_declared_preview(self) -> None:
        preview = product(
            "construction.preview",
            policy_preview_menu_count=39,
            snapshot_preview_page_count=39,
            gate_page_count=90,
        )
        with self.assertRaisesRegex(module.ConvergeError, "declared scope"):
            self._converge(evidence(products=[product("construction.standard"), preview]))

    def test_converge_rejects_missing_declared_product(self) -> None:
        narrowed = evidence(
            product_keys=["construction.standard"],
            products=[product("construction.standard")],
        )
        with self.assertRaisesRegex(module.ConvergeError, "declared scope"):
            self._converge(narrowed)

    def test_converge_rejects_guard_not_pass(self) -> None:
        with self.assertRaisesRegex(module.ConvergeError, "did not converge"):
            self._converge(evidence(status="FAIL", reason="RELEASE_GATE_GUARD_NOT_PASS", guard_status="FAIL"))

    def test_converge_rejects_module_scope_drift(self) -> None:
        with self.assertRaisesRegex(module.ConvergeError, "declared scope"):
            self._converge(evidence(modules=["smart_construction_core"]))

    def test_converge_reports_invalid_evidence(self) -> None:
        with self.assertRaisesRegex(module.ConvergeError, "invalid"):
            self._converge(b"", returncode=1)

    def test_converge_surfaces_the_module_upgrade_tail(self) -> None:
        # A bare reason code costs another full diagnostic round trip: the entry
        # must carry the upgrade output that explains the failure.
        failed = evidence(
            status="FAIL",
            reason="MODULE_UPGRADE_FAILED",
            module_upgrade_tail="guard.codex.fast.upgrade: mode=fast blocked the upgrade",
        )
        with self.assertRaisesRegex(module.ConvergeError, "codex.fast.upgrade"):
            self._converge(failed)


    def test_converge_rejects_evidence_naming_another_carrier(self) -> None:
        binding = {
            "duty": "demo",
            "database_role": "sc_demo_app",
            "compose_project": "sc-demo-dev",
        }
        payload = dict(evidence_payload())
        payload.update(duty="demo", duty_carrier="sc-backend-odoo-dev",
                       duty_database_role="sc_demo_app",
                       duty_env_file="/opt/projects/secure/daily-runtime-duties/sc-demo-dev.env",
                       operator_env_file_binding="/opt/projects/secure/daily-runtime-duties/sc-demo-dev.env")
        with self.assertRaisesRegex(module.ConvergeError, "another carrier"):
            self._converge((json.dumps(payload) + "\n").encode(), binding=binding)


COUPLE_TARGET = "daily.runtime.candidate.release:"
FACE_TARGET = "daily.runtime.published_face.converge:"
GUARD_TARGET = "verify.daily_dev.product_menu_release_gate.guard"


class DailyRuntimeCandidateReleaseCouplingTests(unittest.TestCase):
    """The code face and the published face must stay in one governed entry.

    A published face that is not re-frozen from the locked contract silently
    drops declared entries from the gated navigation, so decoupling the two faces
    again would reintroduce exactly that user-visible failure. Guard the coupling
    and the proof step, not merely the entry names.
    """

    def _makefile_text(self) -> str:
        return "\n".join(
            path.read_text(encoding="utf-8") for path in sorted((ROOT / "make").glob("*.mk"))
        )

    def test_candidate_release_entry_owns_both_faces(self) -> None:
        text = self._makefile_text()
        lines = [line for line in text.splitlines() if line.startswith(COUPLE_TARGET)]
        self.assertEqual(len(lines), 1, "daily.runtime.candidate.release must exist exactly once")
        prerequisites = lines[0].split(":", 1)[1]
        self.assertIn("verify.daily.runtime.release_orchestration.unit", prerequisites)
        orchestration = (
            ROOT / "scripts" / "ops" / "daily_runtime_release_orchestration.py"
        ).read_text(encoding="utf-8")
        plan_source = orchestration[orchestration.index("def plan_steps"):]
        ordered_targets = [
            "daily.runtime.candidate.bundle_sync",
            "daily.runtime.frontend.build",
            "daily.runtime.database.duty.refresh",
            "daily.runtime.source_revision.align",
            "daily.runtime.published_face.converge",
            "daily.runtime.entry.verify",
        ]
        positions = [
            plan_source.index(
                "target=PUBLISHED_FACE_TARGET" if target == FACE_TARGET.rstrip(":") else f'target="{target}"'
            )
            for target in ordered_targets
        ]
        self.assertEqual(positions, sorted(positions))

    def test_published_face_refresh_upgrades_projection_code_before_freezing(self) -> None:
        recipe = self._recipe(FACE_TARGET)
        self.assertIn("--upgrade-modules", recipe)
        self.assertRegex(recipe, r"--upgrade-modules \"\$\(DAILY_RUNTIME_PUBLISHED_FACE_UPGRADE_MODULES\)\"")
        self.assertRegex(
            self._makefile_text(),
            r"DAILY_RUNTIME_PUBLISHED_FACE_UPGRADE_MODULES \?= smart_core",
        )

    def test_published_face_has_no_parallel_server_wide_product_scope(self) -> None:
        text = self._makefile_text()
        self.assertIn(
            "DAILY_RUNTIME_PUBLISHED_FACE_PRODUCT_KEYS ?=\n",
            text,
        )
        self.assertNotIn("DAILY_PRODUCT_NAVIGATION_PRODUCT_KEYS", text)
        self.assertNotIn("DAILY_PRODUCT_MENU_PRODUCT_KEYS", text)
        self.assertNotIn("DAILY_DEV_PRODUCT_MENU_DUTY", text)

    def test_remote_product_scope_reuses_the_existing_duty_authority(self) -> None:
        self.assertIn(
            "edition_release.resolve_release_duty(duty_name)",
            module.REMOTE_CONVERGE,
        )
        self.assertIn(
            "edition_release.assert_declared_product_key(",
            module.REMOTE_CONVERGE,
        )

    def test_remote_converge_binds_make_environment_on_the_command_line(self) -> None:
        # The duty environment file declares the *container* ENV (a demo duty says
        # ``ENV=demo``), while the make entries below it are operator entries that
        # require ``ENV=dev``.  Command-line assignments keep the included file from
        # overriding the operator ENV, and binding the duty's own file keeps the
        # checkout's legacy carrier out of the environment the recipes inherit.
        source = SCRIPT.read_text(encoding="utf-8")
        self.assertIn('"ENV_FILE": str(duty_env_file)', source)
        self.assertIn('"COMPOSE_PROJECT_NAME": carrier', source)
        self.assertIn('"DB_USER": role', source)
        self.assertIn('"ENV_FILE=" + str(duty_env_file)', source)
        self.assertIn('"COMPOSE_PROJECT_NAME=" + carrier', source)
        self.assertIn('"DB_USER=" + role', source)
        self.assertNotIn('"ENV_FILE=" + env_file', source)
        self.assertNotIn('"mod.upgrade"', source)
        self.assertIn('"daily.runtime.database.duty.upgrade"', source)
        self.assertIn('[make_bin, *MAKE_BINDINGS, "release.daily_product_navigation.converge"]', source)

    def test_remote_converge_refuses_an_operator_env_of_another_carrier(self) -> None:
        # 2026-10-19: .env.dev still declared the pre-governance project, the make
        # include exported its COMPOSE_PROJECT_NAME/DB_USER, and the module upgrade
        # ran against the preserved historic source.  The remote must stop instead.
        source = SCRIPT.read_text(encoding="utf-8")
        self.assertIn("OPERATOR_ENV_CARRIER_MISMATCH", source)
        self.assertIn("DUTY_ENV_CARRIER_MISMATCH", source)
        self.assertIn("DUTY_ENV_ROLE_MISMATCH", source)
        self.assertIn("carrier_owner(candidate)", source)


    def test_published_face_entry_does_not_forward_the_legacy_operator_env(self) -> None:
        # The duty's own environment file is resolved remotely from the duty
        # declaration.  Forwarding the checkout's ``.env.dev`` was the 2026-10-19
        # defect: it still declared the pre-governance project, and the module
        # upgrade ran against the preserved historic source.
        recipe = self._recipe(FACE_TARGET)
        self.assertNotIn("--env-file", recipe)
        self.assertIn("$(DAILY_RUNTIME_DUTY_FLAG)", recipe)
        self.assertEqual(module.DEFAULT_ENV_FILE, "")

    def test_face_freeze_declares_the_intentional_module_upgrade(self) -> None:
        # ``guard.codex.fast.upgrade`` blocks an undeclared upgrade, so a freeze that
        # cannot declare its own upgrade intent can never make new projection code
        # live and silently re-freezes the previous contract.
        source = SCRIPT.read_text(encoding="utf-8")
        self.assertIn('"CODEX_NEED_UPGRADE": "1"', source)
        self.assertIn('"CODEX_MODULES": ",".join(modules)', source)

    def _recipe(self, target: str) -> str:
        lines = self._makefile_text().splitlines()
        starts = [index for index, line in enumerate(lines) if line.startswith(target)]
        self.assertEqual(len(starts), 1, f"{target} must exist exactly once")
        start = starts[0]
        body = [lines[start]]
        for line in lines[start + 1:]:
            if line.startswith("\t") or not line.strip():
                body.append(line)
                continue
            break
        return "\n".join(body)

    def test_published_face_refresh_is_proved_by_the_release_gate_guard(self) -> None:
        # A refresh without the guard could freeze a face nobody proved, so the
        # proof step must stay inside the refresh entry itself.
        self.assertIn(GUARD_TARGET, self._recipe("release.daily_product_navigation.converge:"))
        self.assertEqual(len([line for line in self._makefile_text().splitlines() if line.startswith(FACE_TARGET)]), 1)


if __name__ == "__main__":
    unittest.main()
