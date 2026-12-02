"""Actor authorization must precede privileged derived-attachment writes."""
from unittest.mock import patch

from odoo.tests import TransactionCase, tagged

from odoo.addons.smart_core.handlers.file_download import FileDownloadHandler


@tagged("post_install", "-at_install")
class TestFileDownloadAuthorization(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.actor = cls.env["res.users"].create({
            "name": "Download authority actor",
            "login": "test_download_authority_actor",
            "company_id": cls.env.company.id,
            "company_ids": [(6, 0, cls.env.company.ids)],
            "groups_id": [(6, 0, [cls.env.ref("base.group_user").id])],
        })
        cls.subject = cls.env["res.partner"].create({
            "name": "Download authority subject", "company_id": cls.env.company.id,
        })

    def _download(self):
        url = "legacy-file://authority-test-%s.pdf" % self.subject.id
        payload = {"intent": "file.download", "params": {
            "model": "res.partner", "res_id": self.subject.id, "url": url,
        }}
        handler = FileDownloadHandler(self.env(user=self.actor.id), payload=payload)
        # File bytes and external legacy storage are unrelated to actor admission.
        with patch.object(FileDownloadHandler, "_read_legacy_file", return_value={}):
            result = handler.run(payload=payload)
        attachments = self.env["ir.attachment"].sudo().search([("url", "=", url)])
        return result, attachments

    def test_record_rule_denial_creates_no_attachment(self):
        self.env["ir.rule"].create({
            "name": "Deny the download test subject",
            "model_id": self.env["ir.model"]._get_id("res.partner"),
            "domain_force": "[('id', '!=', %s)]" % self.subject.id,
            "perm_read": True,
        })
        result, attachments = self._download()
        self.assertFalse(result["ok"])
        self.assertEqual(result["code"], 403)
        self.assertFalse(attachments, "denial must precede sudo create, without an HTTP rollback")

    def test_native_acl_denial_creates_no_attachment(self):
        self.env["ir.model.access"].search([
            ("model_id.model", "=", "res.partner"), ("perm_read", "=", True),
        ]).write({"perm_read": False})
        result, attachments = self._download()
        self.assertFalse(result["ok"])
        self.assertEqual(result["code"], 403)
        self.assertFalse(attachments)

    def test_allowed_actor_materializes_attachment_for_authorized_subject(self):
        result, attachments = self._download()
        self.assertTrue(result["ok"], result)
        self.assertEqual(len(attachments), 1)
        self.assertEqual(attachments.res_model, "res.partner")
        self.assertEqual(attachments.res_id, self.subject.id)
        self.assertEqual(result["data"]["id"], attachments.id)
