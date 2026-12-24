import io
import json
from pathlib import Path
import tarfile
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from scripts.dev import product_test_template_archive as archive


class TestProductTestTemplateArchive(unittest.TestCase):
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


if __name__ == "__main__":
    unittest.main()
