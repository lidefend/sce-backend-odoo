import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from scripts.dev import product_test_template_archive as archive


class TestProductTestTemplateArchive(unittest.TestCase):
    def test_identity_reuses_rotating_test_credentials_only(self):
        start = {
            "schema": "install-inputs",
            "odoo_image": "odoo-image",
            "postgres_image": "postgres-image",
            "template_module": "smart_construction_scene",
            "profile": {"DB_NAME": "sc_test", "JWT_SECRET": "old", "DB_PASSWORD": "old", "ADMIN_PASSWD": "old"},
        }
        rotated = {**start, "profile": {**start["profile"], "JWT_SECRET": "new", "DB_PASSWORD": "new", "ADMIN_PASSWD": "new"}}
        self.assertEqual(archive.archive_identity(**start), archive.archive_identity(**rotated))
        for key in ("schema", "odoo_image", "postgres_image", "template_module"):
            with self.subTest(key=key):
                self.assertNotEqual(archive.archive_identity(**start), archive.archive_identity(**{**start, key: "changed"}))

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
