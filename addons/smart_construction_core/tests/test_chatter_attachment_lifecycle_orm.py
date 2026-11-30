# -*- coding: utf-8 -*-
import base64

from odoo.tests.common import TransactionCase, tagged

from odoo.addons.smart_core.handlers.chatter_post import ChatterPostHandler
from odoo.addons.smart_core.handlers.chatter_timeline import ChatterTimelineHandler
from odoo.addons.smart_core.handlers.file_upload import FileUploadHandler


@tagged("post_install", "-at_install", "chatter_attachment_lifecycle_orm")
class TestChatterAttachmentLifecycleOrm(TransactionCase):
    """Real-ORM proof for upload policy and native message attachment relations."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.ref("base.main_company")
        cls.project_manager_group = cls.env.ref(
            "smart_construction_core.group_sc_cap_project_manager"
        )
        cls.author = cls.env["res.users"].with_context(
            no_reset_password=True
        ).create(
            {
                "name": "Collaboration Attachment Author",
                "login": "collab_attachment_author",
                "email": "collab_attachment_author@example.invalid",
                "company_id": cls.company.id,
                "company_ids": [(6, 0, [cls.company.id])],
                "groups_id": [
                    (
                        6,
                        0,
                        [
                            cls.env.ref("base.group_user").id,
                            cls.project_manager_group.id,
                        ],
                    )
                ],
            }
        )
        project_context = {
            **cls.env.context,
            "allowed_company_ids": [cls.company.id],
            "mail_create_nosubscribe": True,
            "tracking_disable": True,
        }
        Project = cls.env["project.project"].with_context(project_context)
        cls.project = Project.create(
            {
                "name": "Collaboration attachment project",
                "company_id": cls.company.id,
                "user_id": cls.author.id,
                "privacy_visibility": "followers",
            }
        )
        cls.other_project = Project.create(
            {
                "name": "Collaboration attachment other project",
                "company_id": cls.company.id,
                "user_id": cls.author.id,
                "privacy_visibility": "followers",
            }
        )

    def _env(self):
        return self.env(
            user=self.author,
            context={
                **self.env.context,
                "allowed_company_ids": [self.company.id],
                "tracking_disable": True,
            },
        )

    def _upload(self, project=None, **params):
        return FileUploadHandler(
            self._env(),
            context={"trace_id": "chatter-attachment-lifecycle-upload"},
            payload={
                "params": {
                    "model": "project.project",
                    "res_id": (project or self.project).id,
                    "name": "evidence.txt",
                    "mimetype": "text/plain",
                    "data": base64.b64encode(b"attachment lifecycle evidence").decode("ascii"),
                    **params,
                }
            },
        ).handle()

    def _post(self, attachment_ids, project=None, *, mode="message", body="Comment with evidence"):
        return ChatterPostHandler(
            self._env(),
            context={"trace_id": "chatter-attachment-lifecycle-post"},
            payload={
                "params": {
                    "model": "project.project",
                    "res_id": (project or self.project).id,
                    "body": body,
                    "subject": "Attachment lifecycle",
                    "mode": mode,
                    "attachment_ids": attachment_ids,
                }
            },
        ).handle()

    def _timeline(self, project=None, **params):
        return ChatterTimelineHandler(
            self._env(),
            context={"trace_id": "chatter-attachment-lifecycle-timeline"},
            payload={
                "params": {
                    "model": "project.project",
                    "res_id": (project or self.project).id,
                    "include_audit": False,
                    "scope": "activity",
                    "limit": 120,
                    **params,
                }
            },
        ).handle()

    def test_upload_and_comment_create_native_message_attachment_relation(self):
        upload = self._upload()

        self.assertTrue(upload["ok"], upload)
        attachment = self.env["ir.attachment"].browse(upload["data"]["id"])
        self.assertEqual(attachment.res_model, "project.project")
        self.assertEqual(attachment.res_id, self.project.id)
        self.assertIn(
            attachment,
            self.env["ir.attachment"].search(
                [
                    ("res_model", "=", "project.project"),
                    ("res_id", "=", self.project.id),
                ]
            ),
        )

        post = self._post([attachment.id])

        self.assertTrue(post["ok"], post)
        message = self.env["mail.message"].browse(
            post["data"]["result"]["message_id"]
        )
        self.assertIn(attachment, message.attachment_ids)
        self.env.cr.execute(
            """
            SELECT message_id, attachment_id
              FROM message_attachment_rel
             WHERE message_id = %s
               AND attachment_id = %s
            """,
            (message.id, attachment.id),
        )
        self.assertEqual(self.env.cr.fetchone(), (message.id, attachment.id))

    def test_attachment_from_another_record_cannot_join_message(self):
        other_upload = self._upload(project=self.other_project)
        self.assertTrue(other_upload["ok"], other_upload)
        other_attachment_id = other_upload["data"]["id"]
        before = self.env["mail.message"].search_count(
            [
                ("model", "=", "project.project"),
                ("res_id", "=", self.project.id),
                ("message_type", "=", "comment"),
            ]
        )

        post = self._post([other_attachment_id])

        self.assertFalse(post["ok"])
        self.assertEqual(post["code"], 400)
        self.assertEqual(
            post["error"]["message"],
            "附件不属于当前业务记录或无权访问",
        )
        self.assertEqual(
            self.env["mail.message"].search_count(
                [
                    ("model", "=", "project.project"),
                    ("res_id", "=", self.project.id),
                    ("message_type", "=", "comment"),
                ]
            ),
            before,
        )

    def test_timeline_projects_message_and_note_attachments_by_native_relation(self):
        message_upload = self._upload()
        note_upload = self._upload()
        self.assertTrue(message_upload["ok"], message_upload)
        self.assertTrue(note_upload["ok"], note_upload)

        message_post = self._post([message_upload["data"]["id"]])
        note_post = self._post(
            [note_upload["data"]["id"]],
            mode="note",
            body="Internal note with evidence",
        )
        self.assertTrue(message_post["ok"], message_post)
        self.assertTrue(note_post["ok"], note_post)

        data, _meta = self._timeline()
        items = {
            item["message"]["id"]: item
            for item in data["items"]
            if item.get("type") == "message"
        }
        message_item = items[message_post["data"]["result"]["message_id"]]
        note_item = items[note_post["data"]["result"]["message_id"]]

        self.assertEqual(message_item["subtype"], "mail.mt_comment")
        self.assertEqual(note_item["subtype"], "mail.mt_note")
        self.assertEqual(
            [attachment["id"] for attachment in message_item["message"]["attachments"]],
            [message_upload["data"]["id"]],
        )
        self.assertEqual(
            [attachment["id"] for attachment in note_item["message"]["attachments"]],
            [note_upload["data"]["id"]],
        )
        for attachment in (
            message_item["message"]["attachments"]
            + note_item["message"]["attachments"]
        ):
            self.assertEqual(attachment["can_download"], True)
            self.assertEqual(attachment["download_intent"], "file.download")

    def test_non_allowlisted_model_fails_before_attachment_creation(self):
        result = FileUploadHandler(
            self._env(),
            context={"trace_id": "chatter-attachment-lifecycle-denied"},
            payload={
                "params": {
                    "model": "res.company",
                    "res_id": self.company.id,
                    "name": "evidence.txt",
                    "mimetype": "text/plain",
                    "data": base64.b64encode(b"denied").decode("ascii"),
                }
            },
        ).handle()

        self.assertFalse(result["ok"])
        self.assertEqual(result["code"], 403)
        self.assertEqual(result["error"]["message"], "模型不允许上传附件")
