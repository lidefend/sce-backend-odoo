# -*- coding: utf-8 -*-
from odoo.tests.common import TransactionCase, tagged

from odoo.addons.smart_core.handlers.chatter_post import ChatterPostHandler


@tagged("post_install", "-at_install", "chatter_post_authorization_orm")
class TestChatterPostAuthorizationOrm(TransactionCase):
    """Real-ORM proof for the native chatter.post message lifecycle."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company_a = cls.env.ref("base.main_company")
        cls.company_b = cls.env["res.company"].create(
            {"name": "Chatter post authorization company B"}
        )
        cls.base_user_group = cls.env.ref("base.group_user")
        cls.project_read_group = cls.env.ref(
            "smart_construction_core.group_sc_cap_project_read"
        )
        cls.project_manager_group = cls.env.ref(
            "smart_construction_core.group_sc_cap_project_manager"
        )
        cls.inbox_group = cls.env.ref("mail.group_mail_notification_type_inbox")

        cls.author = cls._create_internal_user(
            "collab_author_r1r2",
            cls.company_a,
            [cls.company_a],
            cls.project_manager_group,
        )
        cls.reader = cls._create_internal_user(
            "collab_reader_r1r2",
            cls.company_a,
            [cls.company_a],
            cls.project_manager_group,
        )
        cls.same_company_denied = cls._create_internal_user(
            "collab_same_company_denied_r1r2",
            cls.company_a,
            [cls.company_a],
            cls.project_read_group,
        )
        cls.cross_company_user = cls._create_internal_user(
            "collab_cross_company_r1r2",
            cls.company_b,
            [cls.company_b],
            cls.project_manager_group,
        )
        cls.portal_user = cls.env["res.users"].with_context(
            no_reset_password=True
        ).create(
            {
                "name": "Chatter portal r1r2",
                "login": "collab_portal_r1r2",
                "email": "collab_portal_r1r2@example.invalid",
                "company_id": cls.company_a.id,
                "company_ids": [(6, 0, [cls.company_a.id])],
                "groups_id": [(6, 0, [cls.env.ref("base.group_portal").id])],
            }
        )
        cls.inactive_user = cls._create_internal_user(
            "collab_inactive_r1r2",
            cls.company_a,
            [cls.company_a],
            cls.project_manager_group,
        )
        cls.inactive_user.active = False

        project_context = {
            **cls.env.context,
            "allowed_company_ids": [cls.company_a.id, cls.company_b.id],
            "mail_create_nosubscribe": True,
            "mail_post_autofollow": False,
            "tracking_disable": True,
        }
        Project = cls.env["project.project"].with_context(project_context)
        cls.project = Project.create(
            {
                "name": "Chatter post authorization project",
                "company_id": cls.company_a.id,
                "user_id": cls.author.id,
                "privacy_visibility": "followers",
            }
        )
        cls.other_project = Project.create(
            {
                "name": "Chatter post other project",
                "company_id": cls.company_a.id,
                "user_id": cls.author.id,
                "privacy_visibility": "followers",
            }
        )
        cls.missing_user_id = max(
            cls.author.id,
            cls.reader.id,
            cls.same_company_denied.id,
            cls.cross_company_user.id,
            cls.portal_user.id,
            cls.inactive_user.id,
        ) + 100000
        cls.missing_partner_id = max(
            cls.author.partner_id.id,
            cls.reader.partner_id.id,
            cls.portal_user.partner_id.id,
        ) + 100000

    @classmethod
    def _create_internal_user(cls, login, company, companies, capability_group):
        user = cls.env["res.users"].with_context(no_reset_password=True).create(
            {
                "name": login.replace("_", " ").title(),
                "login": login,
                "email": f"{login}@example.invalid",
                "company_id": company.id,
                "company_ids": [(6, 0, [row.id for row in companies])],
                "groups_id": [
                    (
                        6,
                        0,
                        [
                            cls.base_user_group.id,
                            capability_group.id,
                            cls.inbox_group.id,
                        ],
                    )
                ],
            }
        )
        user.notification_type = "inbox"
        return user

    def _caller_env(self, user=None):
        return self.env(
            user=user or self.author,
            context={
                **self.env.context,
                "allowed_company_ids": [self.company_a.id],
                "tracking_disable": True,
            },
        )

    def _post(
        self,
        *,
        mode="message",
        body="<p>Chatter post ORM evidence</p>",
        subject="Chatter post ORM evidence",
        res_id=None,
        **params,
    ):
        payload = {
            "model": "project.project",
            "res_id": res_id or self.project.id,
            "body": body,
            "subject": subject,
            "mode": mode,
            **params,
        }
        return ChatterPostHandler(
            self._caller_env(),
            context={"trace_id": "chatter-post-authorization-orm"},
            payload={"params": payload},
        ).handle()

    def _message_count(self, project=None):
        return self.env["mail.message"].search_count(
            [
                ("model", "=", "project.project"),
                ("res_id", "=", (project or self.project).id),
                ("message_type", "=", "comment"),
            ]
        )

    def test_comment_uses_native_message_post_and_creates_inbox_notification(self):
        self.assertEqual(self.reader.notification_type, "inbox")
        self.assertFalse(
            self.env["mail.followers"].search_count(
                [
                    ("res_model", "=", "project.project"),
                    ("res_id", "=", self.project.id),
                    ("partner_id", "=", self.reader.partner_id.id),
                ]
            )
        )

        result = self._post(mention_user_ids=[self.reader.id])

        self.assertTrue(result["ok"], result)
        message = self.env["mail.message"].browse(
            result["data"]["result"]["message_id"]
        )
        self.assertTrue(message.exists())
        self.assertEqual(message.model, "project.project")
        self.assertEqual(message.res_id, self.project.id)
        self.assertEqual(message.message_type, "comment")
        self.assertEqual(message.subtype_id, self.env.ref("mail.mt_comment"))
        self.assertEqual(message.author_id, self.author.partner_id)
        self.assertIn(self.reader.partner_id.id, message.partner_ids.ids)
        notification = self.env["mail.notification"].search(
            [
                ("mail_message_id", "=", message.id),
                ("res_partner_id", "=", self.reader.partner_id.id),
                ("notification_type", "=", "inbox"),
            ]
        )
        self.assertEqual(len(notification), 1)
        self.assertFalse(notification.is_read)
        self.assertFalse(
            self.env["mail.followers"].search_count(
                [
                    ("res_model", "=", "project.project"),
                    ("res_id", "=", self.project.id),
                    ("partner_id", "=", self.reader.partner_id.id),
                ]
            )
        )

    def test_note_uses_native_note_subtype_and_has_no_recipients(self):
        result = self._post(
            mode="note",
            body="<p>Internal collaboration note</p>",
            subject="Internal note",
        )

        self.assertTrue(result["ok"], result)
        message = self.env["mail.message"].browse(
            result["data"]["result"]["message_id"]
        )
        self.assertEqual(message.subtype_id, self.env.ref("mail.mt_note"))
        self.assertFalse(message.partner_ids)
        self.assertFalse(
            self.env["mail.notification"].search_count(
                [("mail_message_id", "=", message.id)]
            )
        )

    def test_authorized_partner_id_is_accepted_as_recipient(self):
        result = self._post(partner_ids=[self.reader.partner_id.id])

        self.assertTrue(result["ok"], result)
        message = self.env["mail.message"].browse(
            result["data"]["result"]["message_id"]
        )
        self.assertIn(self.reader.partner_id.id, message.partner_ids.ids)
        self.assertTrue(
            self.env["mail.notification"].search_count(
                [
                    ("mail_message_id", "=", message.id),
                    ("res_partner_id", "=", self.reader.partner_id.id),
                    ("notification_type", "=", "inbox"),
                ]
            )
        )

    def test_note_rejects_explicit_recipient_without_creating_message(self):
        before = self._message_count()

        result = self._post(mode="note", mention_user_ids=[self.reader.id])

        self.assertFalse(result["ok"])
        self.assertEqual(result["code"], 400)
        self.assertEqual(result["error"]["message"], "内部备注不能指定通知接收人")
        self.assertEqual(self._message_count(), before)

    def test_same_company_user_without_record_read_is_rejected(self):
        before = self._message_count()
        denied_env = self.env(
            user=self.same_company_denied,
            context={
                **self.env.context,
                "allowed_company_ids": [self.company_a.id],
                "tracking_disable": True,
            },
        )
        self.assertFalse(
            denied_env["project.project"].search(
                [("id", "=", self.project.id)]
            )
        )

        result = self._post(mention_user_ids=[self.same_company_denied.id])

        self.assertFalse(result["ok"])
        self.assertEqual(result["code"], 403)
        self.assertEqual(result["error"]["reason_code"], "PERMISSION_DENIED")
        self.assertEqual(self._message_count(), before)

    def test_cross_company_portal_and_missing_recipients_are_rejected(self):
        cases = [
            {"mention_user_ids": [self.cross_company_user.id]},
            {"mention_user_ids": [self.portal_user.id]},
            {"mention_user_ids": [self.inactive_user.id]},
            {"mention_user_ids": [self.missing_user_id]},
            {"partner_ids": [self.missing_partner_id]},
            {"partner_ids": [self.same_company_denied.partner_id.id]},
            {"body": f"@{self.same_company_denied.login}"},
        ]
        before = self._message_count()

        for params in cases:
            with self.subTest(params=params):
                result = self._post(**params)
                self.assertFalse(result["ok"])
                self.assertEqual(result["code"], 403)
                self.assertEqual(
                    result["error"]["reason_code"],
                    "PERMISSION_DENIED",
                )

        self.assertEqual(self._message_count(), before)

    def test_mixed_recipients_are_all_or_none(self):
        before = self._message_count()

        result = self._post(
            mention_user_ids=[
                self.reader.id,
                self.same_company_denied.id,
            ]
        )

        self.assertFalse(result["ok"])
        self.assertEqual(result["code"], 403)
        self.assertEqual(result["error"]["reason_code"], "PERMISSION_DENIED")
        self.assertEqual(self._message_count(), before)

    def test_parent_must_belong_to_same_business_record(self):
        other_message = self.other_project.message_post(
            body="<p>Other project parent</p>",
            subtype_xmlid="mail.mt_comment",
        )
        before = self._message_count()

        result = self._post(parent_id=other_message.id)

        self.assertFalse(result["ok"])
        self.assertEqual(result["code"], 400)
        self.assertEqual(result["error"]["message"], "回复消息不属于当前业务记录")
        self.assertEqual(self._message_count(), before)

    def test_reply_to_same_record_sets_parent(self):
        parent = self.project.message_post(
            body="<p>Same project parent</p>",
            subtype_xmlid="mail.mt_comment",
        )

        result = self._post(parent_id=parent.id, body="<p>Thread reply</p>")

        self.assertTrue(result["ok"], result)
        reply = self.env["mail.message"].browse(
            result["data"]["result"]["message_id"]
        )
        self.assertEqual(reply.parent_id, parent.parent_id or parent)
