from __future__ import annotations

import importlib.util
import json
import os
import re
import runpy
import subprocess
import tempfile
import sys
import types
import unittest
from pathlib import Path
from unittest import mock


ROOT = Path(__file__).resolve().parents[2]
SCRIPT_PATH = ROOT / "scripts/dev/local_dev_product_release_prepare.py"
SPEC = importlib.util.spec_from_file_location(
    "local_dev_product_release_prepare",
    SCRIPT_PATH,
)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(MODULE)


class LocalDevProductReleasePrepareTest(unittest.TestCase):
    def test_identity_is_exact_and_fail_closed(self):
        revision = "a" * 40
        self.assertEqual(
            MODULE.validate_identity(
                database="sc_dev_demo",
                environment="dev",
                source_revision=revision,
            )["source_revision"],
            revision,
        )
        for values, message in (
            (
                {
                    "database": "sc_demo",
                    "environment": "dev",
                    "source_revision": revision,
                },
                "DATABASE_DENIED",
            ),
            (
                {
                    "database": "sc_dev_demo",
                    "environment": "acceptance",
                    "source_revision": revision,
                },
                "ENVIRONMENT_DENIED",
            ),
            (
                {
                    "database": "sc_dev_demo",
                    "environment": "dev",
                    "source_revision": "abc123",
                },
                "SOURCE_REVISION_REQUIRED",
            ),
        ):
            with self.subTest(values=values), self.assertRaisesRegex(
                RuntimeError, message
            ):
                MODULE.validate_identity(**values)

    def test_release_version_uses_exact_source_prefix(self):
        revision = "fab3415370b513e1fbb453d317e8b316171785f5"
        self.assertEqual(MODULE.release_version(revision), "local-dev-fab3415370b5")
        with self.assertRaisesRegex(RuntimeError, "SOURCE_REVISION_REQUIRED"):
            MODULE.release_version("fab3415")

    def release_fixture(self):
        from scripts.dev import local_platform_release_apply as platform

        env = mock.MagicMock()
        env.cr.dbname = MODULE.EXPECTED_DATABASE
        records = env["sc.edition.release.snapshot"].sudo()
        records.with_context.return_value.search_count.return_value = 1
        snapshot = records.browse.return_value
        snapshot.id, snapshot.state = 17, "released"
        snapshot.product_key = MODULE.PRODUCT_KEY
        snapshot.version = MODULE.release_version("a" * 40)
        snapshot.active = snapshot.is_active = True
        policy = {"product_key": MODULE.PRODUCT_KEY,
                  "business_scene_composition": {"scenarios": [{"key": "fixture"}]}}
        summary = dict(fingerprint="local", policy_sha256="draft", page_count=149, total_page_count=151)
        snapshot.snapshot_json = dict(policy=policy, policy_sha256=platform._stable_sha256(policy),
                                      release_draft=summary, business_scene_composition=policy["business_scene_composition"])
        snapshot.meta_json = {"release_draft": dict(summary, diff_from_active={"base_snapshot_id": 10})}
        service = mock.Mock(spec=["assert_frozen_release_integrity", "freeze_release_surface", "build_policy_draft_contract"])
        service.freeze_release_surface.return_value = {"id": snapshot.id}
        service.assert_frozen_release_integrity.return_value = {"effective_count": 149, "released_count": 149}
        spec = importlib.util.spec_from_file_location(
            "odoo.addons.smart_core.utils.product_release", ROOT / "addons/smart_core/utils/product_release.py"
        )
        runtime = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(runtime)
        source = mock.patch.dict(os.environ, SC_SOURCE_REVISION="a" * 40)
        source.start()
        self.addCleanup(source.stop)
        modules = {
            spec.name: runtime,
            "odoo.addons.smart_core.delivery.edition_release_snapshot_service":
                types.SimpleNamespace(EditionReleaseSnapshotService=lambda env: service),
            "odoo.addons.smart_core.delivery.effective_delivery_inputs":
                types.SimpleNamespace(_load_platform_release_gate=lambda *a, **kw: dict(applied=True, snapshot_id=17)),
        }
        patch = mock.patch.dict(sys.modules, modules)
        patch.start()
        self.addCleanup(patch.stop)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        return env, snapshot, service, Path(tmp.name) / "source.json"

    def test_runtime_release_uses_the_same_policy_and_commits_only_after_integrity(self):
        env, snapshot, service, path = self.release_fixture()
        args = dict(source_revision="a" * 40, environment="dev", artifact_path=path)
        for runtime in (None, "unknown", "a" * 39 + "b"):
            with self.subTest(runtime=runtime), mock.patch.dict(os.environ, {
                "PRODUCT_RELEASE_SOURCE_REVISION": args["source_revision"],
                "PRODUCT_RELEASE_ARTIFACT": str(path),
                "SC_ENVIRONMENT": "dev",
            }, clear=True):
                if runtime is not None:
                    os.environ["SC_SOURCE_REVISION"] = runtime
                with self.assertRaisesRegex(RuntimeError, "RUNTIME_REVISION_MISMATCH"):
                    runpy.run_path(str(SCRIPT_PATH), init_globals={"env": env})
                service.freeze_release_surface.assert_not_called()
                env.cr.commit.assert_not_called()
                self.assertFalse(path.exists())
        service.freeze_release_surface.side_effect = ValueError("RELEASE_PREFLIGHT_BLOCKED")
        with self.assertRaisesRegex(ValueError, "PREFLIGHT_BLOCKED"):
            MODULE.prepare_product_release(env, **args)
        service.freeze_release_surface.side_effect = None
        service.assert_frozen_release_integrity.side_effect = ValueError("bad snapshot")
        with self.assertRaisesRegex(ValueError, "bad snapshot"):
            MODULE.prepare_product_release(env, **args)
        env.cr.commit.assert_not_called()
        self.assertFalse(path.exists())
        service.assert_frozen_release_integrity.side_effect = None
        result = MODULE.prepare_product_release(env, **args)
        env.cr.commit.assert_called_once()
        self.assertEqual(result["identity"]["runtime_source_revision"], args["source_revision"])
        self.assertNotIn("policy_override", service.freeze_release_surface.call_args.kwargs)
        self.assertEqual(json.loads(path.read_text())["source_policy"], snapshot.snapshot_json["policy"])
        self.assertEqual(result["source_draft"]["scenario_count"], 1)
        self.assertEqual(result["source_draft"]["fingerprint"], "local")
        self.assertEqual(result["runtime_release"]["effective_page_count"], 149)
        self.assertEqual(result["runtime_release"]["diff_from_active"]["base_snapshot_id"], 10)

    def test_platform_release(self):
        from scripts.dev import local_platform_release_apply as platform

        env, snapshot, service, path = self.release_fixture()
        MODULE.prepare_product_release(env, source_revision="a" * 40, environment="dev", artifact_path=path)
        env.cr.dbname = platform.EXPECTED_DATABASE
        env.cr.commit.reset_mock()
        snapshot.snapshot_json["release_draft"]["fingerprint"] = "platform"
        with self.assertRaisesRegex(RuntimeError, "SNAPSHOT_DRAFT_MISMATCH"):
            platform.apply_release(env, artifact_path=path)
        env.cr.commit.assert_not_called()
        snapshot.meta_json["release_draft"]["fingerprint"] = "platform"
        result = platform.apply_release(env, artifact_path=path)
        env.cr.commit.assert_called_once()
        self.assertEqual(result["release_draft"]["fingerprint"], "platform")
        self.assertEqual(result["source_draft"]["fingerprint"], "local")
        self.assertEqual(service.freeze_release_surface.call_args.kwargs["policy_override"],
                         snapshot.snapshot_json["policy"])
        data = json.loads(path.read_text())
        data["source_policy"]["product_key"] = "changed"
        path.write_text(json.dumps(data))
        with self.assertRaisesRegex(RuntimeError, "POLICY_DIGEST_MISMATCH"):
            platform.apply_release(env, artifact_path=path)
        env.cr.commit.assert_called_once()

    def test_upgrade_release_readback(self):
        env, snapshot, service, _ = self.release_fixture()
        env["ir.module.module"].sudo().search.return_value.state = "installed"
        group = mock.Mock(_name="res.groups")
        user = mock.Mock(_name="res.users", login="demo_role_finance", groups_id=[group])
        company = mock.Mock()
        here = mock.Mock()
        modules = {
            "odoo.exceptions": types.SimpleNamespace(UserError=ValueError),
            "odoo.addons.smart_core.core.platform_database_contract":
                types.SimpleNamespace(resolve_platform_database=here),
        }
        active = snapshot.snapshot_json["release_draft"]
        active["page_count"] = 148
        for change, status in [
            ({}, "CURRENT"),
            ({"page_count": 149, "fingerprint": "new"}, "PENDING_PUBLICATION"),
            ({"fingerprint": "same-count"}, "PENDING_PUBLICATION"),
            ({"policy_sha256": "changed"}, "PENDING_PUBLICATION"),
            ({"diff_from_active": {"base_snapshot_id": 0}}, "NO_ACTIVE_SNAPSHOT"),
            ({}, "SNAPSHOT_DRAFT_UNAVAILABLE"),
        ]:
            with self.subTest(change=change, status=status), mock.patch.dict(sys.modules, modules), \
                    mock.patch.dict(os.environ, PRODUCT_RELEASE_SOURCE_REVISION="a" * 40):
                here.return_value = "sc_platform_control" if change.get("page_count") == 149 else env.cr.dbname
                if status == "SNAPSHOT_DRAFT_UNAVAILABLE":
                    snapshot.snapshot_json = {}
                env.ref.side_effect = [user, group, company, company.currency_id]
                delta = {"base_snapshot_id": snapshot.id, "sample_added_pages": ["warehouse"] if change else []}
                draft = dict(active, diff_from_active=delta)
                draft.update(change)
                service.build_policy_draft_contract.return_value = draft
                with mock.patch("builtins.print") as output:
                    runpy.run_path(str(SCRIPT_PATH.with_name("local_dev_demo_authority_preflight.py")),
                                   init_globals={"env": env})
                line = output.call_args_list[0].args[0]
                result = json.loads(line.removeprefix("LOCAL_DEV_PRODUCT_RELEASE_READBACK="))
                self.assertEqual(result["source_revision"], "a" * 40)
                self.assertEqual(result["status"], status)
                self.assertEqual(result["diff_from_active"], draft["diff_from_active"])
                if change.get("page_count") == 149:
                    self.assertEqual(result["platform_readback"], "EXTERNAL_NOT_CHECKED")
                    self.assertEqual(result["current_draft"]["page_count"], 149)
                    self.assertEqual(result["effective_snapshot"]["page_count"], 148)
                if status == "PENDING_PUBLICATION":
                    self.assertEqual(result["effective_snapshot"]["snapshot_id"], snapshot.id)
                    self.assertIn("待发布", output.call_args_list[1].args[0])
                elif status == "SNAPSHOT_DRAFT_UNAVAILABLE":
                    self.assertIn("无法对账", output.call_args_list[1].args[0])
        service.freeze_release_surface.assert_not_called()
        env.cr.commit.assert_not_called()

    def test_release_scope(self):
        # Evaluate the real recipe in isolation with inert shell/Make commands.
        text = (ROOT / "make/dev.mk").read_text()
        rules = text[text.index("PRODUCT_RELEASE_SCOPE ?="):text.index("local.dev.contract_snapshot:")]
        rules += "\nguard.prod.forbid local.dev.ready local.dev.write_lease.require: ;\n"
        for scope in (None, "with-platform", "local", "other"):
            with self.subTest(scope=scope), tempfile.TemporaryDirectory() as directory:
                args = ["make", "--no-print-directory", "-f", "-", "local.dev.product_release.prepare.shell",
                        "RUN_ENV=echo", "MAKE=echo", "LOCAL_PLATFORM_RELEASE_ARTIFACT=out/source.json"]
                if scope is not None:
                    args.append("PRODUCT_RELEASE_SCOPE=" + scope)
                if scope != "other":
                    args.append("-n")
                result = subprocess.run(args, input=rules, text=True, cwd=directory,
                                        capture_output=True, env={"PATH": "/usr/bin:/bin"})
                if scope == "other":
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn("PRODUCT_RELEASE_SCOPE must be", result.stderr)
                else:
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(result.stdout.count("< scripts/dev/local_dev_product_release_prepare.py"), 1)
                    self.assertEqual("local.platform LOCAL_PLATFORM_ACTION=shell" in result.stdout, scope != "local")

    def test_catalog_source_and_platform_release_database_are_separate(self):
        self.assertEqual(
            MODULE.validate_release_databases(
                catalog_source_db="sc_dev_demo",
                platform_release_db="sc_platform_control",
            ),
            {
                "catalog_source_db": "sc_dev_demo",
                "platform_release_db": "sc_platform_control",
            },
        )
        for catalog_source_db, platform_release_db, message in (
            (
                "sc_demo",
                "sc_platform_control",
                "CATALOG_SOURCE_DENIED",
            ),
            (
                "sc_dev_demo",
                "sc_dev_demo",
                "PLATFORM_DATABASE_DENIED",
            ),
        ):
            with self.subTest(
                catalog_source_db=catalog_source_db,
                platform_release_db=platform_release_db,
            ), self.assertRaisesRegex(RuntimeError, message):
                MODULE.validate_release_databases(
                    catalog_source_db=catalog_source_db,
                    platform_release_db=platform_release_db,
                )

    def test_make_entry_acquires_write_lease_and_binds_exact_database(self):
        makefile = (ROOT / "make/dev.mk").read_text(encoding="utf-8")
        wrapper = makefile.split(
            "local.dev.product_release.prepare:", 1
        )[1].split("\n\n", 1)[0]
        runner = makefile.split(
            "local.dev.product_release.prepare.run:", 1
        )[1].split("\n\n", 1)[0]
        shell = makefile.split(
            "local.dev.product_release.prepare.shell:", 1
        )[1].split("\n\n", 1)[0]
        self.assertIn("local_dev_write_lease.sh", wrapper)
        self.assertIn("CONFIRM_LOCAL_DEV_PRODUCT_RELEASE", wrapper)
        self.assertIn("local.dev.write_lease.require", runner)
        self.assertIn("PRODUCT_RELEASE_SOURCE_REVISION", runner)
        self.assertIn("DB_NAME=sc_dev_demo", runner)
        self.assertIn("SC_ENVIRONMENT=dev", runner)
        self.assertIn("PRODUCT_RELEASE_SOURCE_REVISION", shell)
        self.assertIn("DB_NAME=sc_dev_demo", shell)
        self.assertIn("SC_ENVIRONMENT=dev", shell)
        self.assertIn(
            "scripts/dev/local_dev_product_release_prepare.py",
            shell,
        )
        self.assertNotRegex(runner + shell, re.compile(r"DB_NAME=sc_demo(?!\w)"))


if __name__ == "__main__":
    unittest.main()
