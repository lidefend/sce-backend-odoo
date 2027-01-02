import io
import json
import os
from pathlib import Path
import tarfile
from tempfile import TemporaryDirectory
import threading
import time
import unittest
from unittest.mock import Mock, patch

from scripts.dev import product_test_template_archive as archive


class TestProductTestTemplateArchive(unittest.TestCase):
    def write_asset(
        self,
        directory,
        identity,
        payload=b"fixture",
        compatibility=None,
    ):
        directory.mkdir(parents=True, exist_ok=True)
        dump = directory / "template.dump"
        dump.write_bytes(payload)
        manifest = {
            "version": archive.ARCHIVE_VERSION,
            "identity": identity,
            "dump_sha256": archive.file_digest(dump),
        }
        if compatibility is not None:
            compatibility_file = directory / "compatibility.json"
            compatibility_file.write_text(json.dumps(compatibility))
            manifest["compatibility_sha256"] = archive.file_digest(
                compatibility_file
            )
        (directory / "identity.json").write_text(json.dumps(manifest))

    def test_identity_reuses_rotating_test_credentials_only(self):
        start = {
            "schema": "install-inputs",
            "odoo_runtime": "odoo-runtime",
            "base_image": "pinned-base",
            "postgres_image": "postgres-image",
            "template_module": "smart_construction_scene",
            "profile": {"DB_NAME": "sc_test", "JWT_SECRET": "old", "DB_PASSWORD": "old", "ADMIN_PASSWD": "old"},
        }
        rotated = {**start, "profile": {**start["profile"], "JWT_SECRET": "new", "DB_PASSWORD": "new", "ADMIN_PASSWD": "new"}}
        self.assertEqual(archive.archive_identity(**start), archive.archive_identity(**rotated))
        for key in ("schema", "odoo_runtime", "base_image", "postgres_image", "template_module"):
            with self.subTest(key=key):
                self.assertNotEqual(archive.archive_identity(**start), archive.archive_identity(**{**start, key: "changed"}))

    def test_independent_export_times_keep_the_same_runtime_fingerprint(self):
        def fingerprint(timestamp, dependency=b"odoo==17", bytecode=b"instructions"):
            stream = io.BytesIO()
            with tarfile.open(fileobj=stream, mode="w") as tar:
                for path, data in {
                    "lib/account.py": b"source",
                    "lib/__pycache__/account.cpython-310.pyc": (
                        b"\xa7\x0d\r\n" + bytes(4) + timestamp.to_bytes(4, "little") + bytes(4) + bytecode
                    ),
                    "lib/dependencies.txt": dependency,
                }.items():
                    member = tarfile.TarInfo(path)
                    member.size = len(data)
                    member.mtime = timestamp
                    tar.addfile(member, io.BytesIO(data))
            stream.seek(0)
            return archive.image_filesystem_fingerprint(stream)

        self.assertEqual(fingerprint(1000), fingerprint(2000))
        self.assertNotEqual(fingerprint(1000), fingerprint(2000, dependency=b"odoo==18"))
        self.assertNotEqual(fingerprint(1000), fingerprint(2000, bytecode=b"changed"))

    def test_installation_source_changes_invalidate_reuse(self):
        with TemporaryDirectory() as scratch:
            root = Path(scratch)
            module = root / "addons/test/__manifest__.py"
            module.parent.mkdir(parents=True)
            module.write_text("version 1")
            workflow = root / "unrelated.yml"
            before = archive.installation_source_fingerprint(root, ["addons/test/__manifest__.py", workflow.name])
            workflow.write_text("changed workflow")
            same_install = archive.installation_source_fingerprint(root, ["addons/test/__manifest__.py", workflow.name])
            self.assertEqual(before, same_install)
            module.write_text("version 2")
            self.assertNotEqual(
                before, archive.installation_source_fingerprint(root, ["addons/test/__manifest__.py", workflow.name]),
            )

    def test_pull_request_cache_is_scoped_to_the_owned_repository_and_ref(self):
        with TemporaryDirectory() as scratch:
            event = Path(scratch) / "event.json"
            env = {
                "GITHUB_EVENT_NAME": "pull_request", "GITHUB_ACTOR": "lidefend",
                "GITHUB_REF": "refs/pull/1352/merge", "GITHUB_EVENT_PATH": str(event),
            }
            with patch.dict(archive.os.environ, env, clear=True):
                event.write_text(json.dumps({"number": 1352, "pull_request": {
                    "head": {"repo": {"full_name": "lidefend/sce-backend-odoo"}},
                }}))
                self.assertTrue(archive.scoped_pull_request_cache())
                with patch.dict(archive.os.environ, {"GITHUB_REF": "refs/pull/1351/merge"}):
                    self.assertFalse(archive.scoped_pull_request_cache())
                event.write_text(json.dumps({"number": 1352, "pull_request": {
                    "head": {"repo": {"full_name": "fork/sce-backend-odoo"}},
                }}))
                self.assertFalse(archive.scoped_pull_request_cache())

    def test_checksum_or_identity_mismatch_never_creates_database(self):
        with TemporaryDirectory() as scratch:
            directory = Path(scratch)
            dump = directory / "template.dump"
            dump.write_bytes(b"fixture")
            identity = "a" * 64
            metadata = directory / "identity.json"
            metadata.write_text(json.dumps({
                "version": archive.ARCHIVE_VERSION,
                "identity": identity,
                "dump_sha256": archive.file_digest(dump),
            }))
            self.assertEqual(archive.validated_archive(directory, identity), dump)
            command = Mock()
            self.assertFalse(archive.restore_template(
                directory, "b" * 64, [], {}, "sc_test_template__smart_construction_scene", Mock(), command=command,
            ))
            dump.write_bytes(b"changed")
            self.assertFalse(archive.restore_template(
                directory, identity, [], {}, "sc_test_template__smart_construction_scene", Mock(), command=command,
            ))
            command.assert_not_called()

    def test_failed_restore_drops_only_the_template_it_created(self):
        database = "sc_test_template__smart_construction_scene"
        with TemporaryDirectory() as scratch:
            directory = Path(scratch)
            dump = directory / "template.dump"
            dump.write_bytes(b"fixture")
            command = Mock()
            installed = Mock(return_value=False)
            with patch.object(archive, "validated_archive", return_value=dump), patch.object(archive.subprocess, "run"):
                self.assertFalse(archive.restore_template(directory, "a" * 64, ["db"], {}, database, installed, command=command))
            self.assertEqual([call.args[0][1] for call in command.call_args_list], ["createdb", "dropdb"])
            self.assertTrue(all(call.args[0][-1] == database for call in command.call_args_list))

    def test_untrusted_branch_does_not_export(self):
        with patch.dict(archive.os.environ, {"GITHUB_REF": "refs/pull/1351/merge"}), patch.object(archive.subprocess, "run") as run:
            self.assertFalse(archive.export_template(Path("/absent"), "a" * 64, [], {}, "template", {}))
        run.assert_not_called()

    def test_local_asset_identity_binds_restore_inputs_without_credentials(self):
        start = {
            'template_key': 'a' * 64,
            'schema': 'b' * 64,
            'installation_sources': 'c' * 64,
            'odoo_runtime': 'd' * 64,
            'base_image': 'odoo@sha256:' + 'e' * 64,
            'postgres_image': 'sha256:' + 'f' * 64,
            'template_module': 'smart_core',
            'profile': {
                'DB_NAME': 'sc_test',
                'DB_PASSWORD': 'changing-secret',
                'JWT_SECRET': 'changing-secret',
            },
        }
        changed_profile = {
            **start,
            'profile': {
                **start['profile'],
                'DB_PASSWORD': 'rotated-secret',
                'JWT_SECRET': 'rotated-secret',
            },
        }
        self.assertEqual(
            archive.local_asset_identity(**start),
            archive.local_asset_identity(**changed_profile),
        )
        for key in (
            'template_key',
            'schema',
            'installation_sources',
            'odoo_runtime',
            'base_image',
            'postgres_image',
            'template_module',
        ):
            with self.subTest(key=key):
                self.assertNotEqual(
                    archive.local_asset_identity(**start),
                    archive.local_asset_identity(
                        **{**start, key: 'changed'}
                    ),
                )

    def test_local_runtime_fingerprint_is_cached_across_store_instances(self):
        with TemporaryDirectory() as scratch:
            store = archive.LocalTemplateAssetStore(scratch)
            image = 'sha256:' + '1' * 64
            with patch.object(
                archive,
                'odoo_runtime_fingerprint',
                return_value='2' * 64,
            ) as fingerprint:
                self.assertEqual(
                    store.runtime_fingerprint(image),
                    '2' * 64,
                )
                self.assertEqual(
                    archive.LocalTemplateAssetStore(
                        scratch
                    ).runtime_fingerprint(image),
                    '2' * 64,
                )
            fingerprint.assert_called_once_with(image)

    def test_local_compatible_assets_require_a_bound_compatibility_document(self):
        identity = 'a' * 64
        compatibility = {
            'schema': 'local-test-template-upgrade-compatibility/v1',
            'template_key': identity,
            'template_module': 'smart_core',
        }
        with TemporaryDirectory() as scratch:
            store = archive.LocalTemplateAssetStore(scratch)
            directory = store.assets / identity[:2] / identity
            self.write_asset(
                directory,
                identity,
                compatibility=compatibility,
            )
            self.assertEqual(
                store.compatible_assets(),
                [(identity, compatibility)],
            )
            (directory / "compatibility.json").write_text(
                json.dumps({
                    **compatibility,
                    'template_module': 'other',
                })
            )
            self.assertEqual(store.compatible_assets(), [])

    def test_local_baselines_separate_git_commit_and_asset_identities(self):
        asset_identity = 'a' * 64
        main_sha = 'b' * 40
        compatibility = {
            'schema': 'local-test-template-upgrade-compatibility/v1',
            'template_key': asset_identity,
            'template_module': 'smart_core',
        }
        with TemporaryDirectory() as scratch:
            store = archive.LocalTemplateAssetStore(scratch)
            directory = store.assets / asset_identity[:2] / asset_identity
            self.write_asset(
                directory,
                asset_identity,
                compatibility=compatibility,
            )
            self.assertEqual(store.compatible_assets(), [(asset_identity, compatibility)])
            self.assertEqual(store.baseline_assets(), [])
            with self.assertRaisesRegex(
                ValueError,
                'invalid main baseline identity',
            ):
                store.register_baseline(
                    'b' * 64,
                    'smart_core',
                    asset_identity,
                )
            self.assertTrue(store.register_baseline(
                main_sha,
                'smart_core',
                asset_identity,
            ))
            self.assertFalse(store.register_baseline(
                main_sha,
                'smart_core',
                asset_identity,
            ))
            self.assertEqual(
                store.baseline_assets(),
                [(main_sha, asset_identity, compatibility)],
            )
            competing = 'c' * 64
            competing_directory = store.assets / competing[:2] / competing
            self.write_asset(
                competing_directory,
                competing,
                compatibility=compatibility,
            )
            with self.assertRaisesRegex(
                ValueError,
                'competing main baseline',
            ):
                store.register_baseline(
                    main_sha,
                    'smart_core',
                    competing,
                )
            (directory / 'compatibility.json').write_text(
                json.dumps({
                    **compatibility,
                    'template_key': competing,
                })
            )
            self.assertEqual(store.baseline_assets(), [])

    def test_local_asset_publish_is_atomic_immutable_and_single_winner(self):
        identity = 'a' * 64
        calls = []

        def export(directory, asset_identity, pg, env, database, profile):
            calls.append(directory)
            time.sleep(0.03)
            self.write_asset(directory, asset_identity)
            return True

        with TemporaryDirectory() as scratch:
            store = archive.LocalTemplateAssetStore(scratch)
            results = []
            with patch.object(
                archive,
                '_export_archive',
                side_effect=export,
            ):
                threads = [
                    threading.Thread(
                        target=lambda: results.append(
                            store.publish(
                                identity,
                                [],
                                {},
                                'template',
                                {},
                            )
                        )
                    )
                    for _ in range(2)
                ]
                for thread in threads:
                    thread.start()
                for thread in threads:
                    thread.join()
            self.assertEqual(sorted(results), [False, True])
            self.assertEqual(len(calls), 1)
            directory = store._asset_directory(identity)
            self.assertEqual(
                archive.validated_archive(directory, identity),
                directory / 'template.dump',
            )
            self.assertEqual(
                (directory / 'template.dump').stat().st_mode & 0o777,
                0o400,
            )
            self.assertEqual(
                directory.stat().st_mode & 0o777,
                0o500,
            )
            self.assertEqual(list(store.staging.iterdir()), [])
            self.assertFalse(
                store.publish(identity, [], {}, 'template', {})
            )

    def test_local_asset_publish_does_not_expose_failed_staging(self):
        identity = 'b' * 64

        def export(directory, asset_identity, pg, env, database, profile):
            self.write_asset(directory, asset_identity)
            return False

        with TemporaryDirectory() as scratch:
            store = archive.LocalTemplateAssetStore(scratch)
            with patch.object(
                archive,
                '_export_archive',
                side_effect=export,
            ):
                self.assertFalse(
                    store.publish(identity, [], {}, 'template', {})
                )
            self.assertFalse(
                store._asset_directory(identity).exists()
            )
            self.assertEqual(list(store.staging.iterdir()), [])

    def test_local_asset_cleanup_respects_active_restore_lock(self):
        identity = 'c' * 64
        with TemporaryDirectory() as scratch:
            root = Path(scratch)
            store = archive.LocalTemplateAssetStore(root)
            directory = store._asset_directory(identity)
            self.write_asset(directory, identity)
            old = time.time() - 100
            directory.touch()
            os_time = archive.os.utime
            os_time(directory, (old, old))
            directory.chmod(0o500)
            sentinel = root / 'other-worktree-resource'
            sentinel.write_text('keep')
            with store._lock(
                'asset_' + identity,
                exclusive=False,
            ):
                blocked = store.cleanup(
                    max_age_seconds=10,
                    apply=True,
                )
            self.assertEqual(blocked['busy'], [identity])
            self.assertTrue(directory.exists())
            removed = store.cleanup(
                max_age_seconds=10,
                apply=True,
            )
            self.assertEqual(removed['removed'], [identity])
            self.assertFalse(directory.exists())
            self.assertEqual(sentinel.read_text(), 'keep')

    def test_local_asset_root_symlink_is_rejected_for_all_entrypoints(self):
        with TemporaryDirectory() as scratch:
            root = Path(scratch)
            target = root / 'real-store'
            target.mkdir()
            sentinel = target / 'existing-resource'
            sentinel.write_text('must remain')
            alias = root / 'store-alias'
            alias.symlink_to(target, target_is_directory=True)
            operations = {
                'publish': lambda: archive.LocalTemplateAssetStore(
                    alias
                ).publish('a' * 64, [], {}, 'template', {}),
                'restore': lambda: archive.LocalTemplateAssetStore(
                    alias
                ).restore_template(
                    'a' * 64,
                    [],
                    {},
                    'template',
                    Mock(),
                    command=Mock(),
                ),
                'cleanup': lambda: archive.LocalTemplateAssetStore(
                    alias
                ).cleanup(max_age_seconds=0, apply=True),
                'cleanup-cli': lambda: archive.main([
                    'cleanup',
                    '--root',
                    str(alias),
                    '--apply',
                ]),
            }
            with patch.object(archive, '_export_archive') as export, \
                    patch.object(archive, 'restore_template') as restore:
                for name, operation in operations.items():
                    with self.subTest(name=name), self.assertRaisesRegex(
                        ValueError,
                        'root must not.*symlink',
                    ):
                        operation()
            export.assert_not_called()
            restore.assert_not_called()
            self.assertEqual(sentinel.read_text(), 'must remain')
            self.assertEqual(list(target.iterdir()), [sentinel])

    def test_dangling_local_asset_root_symlink_is_rejected(self):
        with TemporaryDirectory() as scratch:
            root = Path(scratch)
            alias = root / 'dangling-store'
            alias.symlink_to(
                root / 'missing-target',
                target_is_directory=True,
            )
            with self.assertRaisesRegex(
                ValueError,
                'root must not.*symlink',
            ):
                archive.LocalTemplateAssetStore(alias)

    def test_parent_symlink_root_is_rejected_for_absolute_and_relative_paths(self):
        with TemporaryDirectory() as scratch:
            root = Path(scratch)
            real_parent = root / 'real-parent'
            real_store = real_parent / 'asset-store'
            identity = 'd' * 64
            self.write_asset(
                real_store
                / 'assets'
                / identity[:2]
                / identity,
                identity,
            )
            sentinel = real_store / 'existing-resource'
            sentinel.write_text('must remain')
            parent_alias = root / 'parent-alias'
            parent_alias.symlink_to(
                real_parent,
                target_is_directory=True,
            )
            absolute_root = parent_alias / 'asset-store'
            relative_root = Path('parent-alias') / 'asset-store'
            with self.assertRaisesRegex(
                ValueError,
                'root must not.*symlink',
            ):
                archive.LocalTemplateAssetStore(absolute_root)
            previous = Path.cwd()
            try:
                os.chdir(root)
                with self.assertRaisesRegex(
                    ValueError,
                    'root must not.*symlink',
                ):
                    archive.LocalTemplateAssetStore(relative_root)
            finally:
                os.chdir(previous)

            operations = {
                'publish': lambda: archive.LocalTemplateAssetStore(
                    absolute_root
                ).publish(identity, [], {}, 'template', {}),
                'restore': lambda: archive.LocalTemplateAssetStore(
                    absolute_root
                ).restore_template(
                    identity,
                    [],
                    {},
                    'template',
                    Mock(),
                    command=Mock(),
                ),
                'cleanup': lambda: archive.LocalTemplateAssetStore(
                    absolute_root
                ).cleanup(max_age_seconds=0, apply=True),
                'cleanup-cli': lambda: archive.main([
                    'cleanup',
                    '--root',
                    str(absolute_root),
                    '--apply',
                ]),
            }
            with patch.object(archive, '_export_archive') as export, \
                    patch.object(archive, 'restore_template') as restore:
                for name, operation in operations.items():
                    with self.subTest(operation=name), self.assertRaisesRegex(
                        ValueError,
                        'root must not.*symlink',
                    ):
                        operation()
            export.assert_not_called()
            restore.assert_not_called()
            asset = (
                real_store
                / 'assets'
                / identity[:2]
                / identity
            )
            self.assertEqual(
                archive.validated_archive(asset, identity),
                asset / 'template.dump',
            )
            self.assertEqual(sentinel.read_text(), 'must remain')


if __name__ == "__main__":
    unittest.main()
