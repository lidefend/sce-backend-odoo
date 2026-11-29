# -*- coding: utf-8 -*-
import base64
import json

from odoo.exceptions import AccessError
from odoo.tests.common import TransactionCase, tagged

from odoo.addons.smart_core.handlers.chatter_events_poll import (
    ChatterEventsPollHandler,
)
from odoo.addons.smart_core.handlers.chatter_timeline import ChatterTimelineHandler


@tagged("post_install", "-at_install", "chatter_timeline_authorization_orm")
class TestChatterTimelineAuthorizationOrm(TransactionCase):
    """Real-ORM proof that timeline metadata follows its parent record."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company_a = cls.env.ref("base.main_company")
        cls.company_b = cls.env["res.company"].create(
            {"name": "Timeline authorization company B"}
        )
        cls.base_user = cls.env.ref("base.group_user")
        cls.project_read = cls.env.ref(
            "smart_construction_core.group_sc_cap_project_read"
        )
        cls.executive_role = cls.env.ref(
            "smart_construction_core.group_sc_role_executive"
        )
        cls.authorized_user = cls._create_user(
            "timeline_authorized",
            cls.company_a,
            [cls.company_a, cls.company_b],
        )
        cls.audit_user = cls._create_user(
            "timeline_audit_authorized",
            cls.company_a,
            [cls.company_a, cls.company_b],
            extra_groups=[cls.executive_role],
        )
        cls.other_project_user = cls._create_user(
            "timeline_other_project",
            cls.company_a,
            [cls.company_a],
        )
        cls.same_company_denied_user = cls._create_user(
            "timeline_same_company_denied",
            cls.company_a,
            [cls.company_a],
        )
        cls.cross_company_user = cls._create_user(
            "timeline_cross_company",
            cls.company_b,
            [cls.company_b],
        )

        context = {
            **cls.env.context,
            "allowed_company_ids": [cls.company_a.id, cls.company_b.id],
            "mail_create_nosubscribe": True,
            "mail_notify_noemail": True,
            "mail_auto_subscribe_no_notify": True,
            "tracking_disable": True,
        }
        Project = cls.env["project.project"].with_context(context)
        cls.project_a = Project.create(
            {
                "name": "Timeline authorized project",
                "company_id": cls.company_a.id,
                "user_id": cls.authorized_user.id,
                "privacy_visibility": "followers",
            }
        )
        cls.project_a.message_subscribe(
            partner_ids=[cls.audit_user.partner_id.id]
        )
        cls.project_a_other = Project.create(
            {
                "name": "Timeline other project",
                "company_id": cls.company_a.id,
                "user_id": cls.other_project_user.id,
                "privacy_visibility": "followers",
            }
        )
        cls.project_b = Project.create(
            {
                "name": "Timeline company B project",
                "company_id": cls.company_b.id,
                "user_id": cls.cross_company_user.id,
                "privacy_visibility": "followers",
            }
        )
        Task = cls.env["project.task"].with_context(context)
        cls.task_a = Task.create(
            {"name": "TIMELINE_AUTHORIZED_RECORD", "project_id": cls.project_a.id}
        )
        cls.task_a_other = Task.create(
            {
                "name": "TIMELINE_OTHER_PROJECT_SECRET",
                "project_id": cls.project_a_other.id,
            }
        )
        cls.task_b = Task.create(
            {
                "name": "TIMELINE_CROSS_COMPANY_SECRET",
                "project_id": cls.project_b.id,
            }
        )
        cls.nonexistent_id = max(
            cls.task_a.id,
            cls.task_a_other.id,
            cls.task_b.id,
        ) + 1000000

        cls.task_a.message_post(
            subject="TIMELINE_AUTHORIZED_MESSAGE",
            body="<p>authorized message body</p>",
        )
        cls.task_a_other.message_post(
            subject="TIMELINE_OTHER_PROJECT_MESSAGE_SECRET",
            body="<p>other project message secret</p>",
        )
        cls.task_b.message_post(
            subject="TIMELINE_CROSS_COMPANY_MESSAGE_SECRET",
            body="<p>cross company message secret</p>",
        )
        cls.attachment_a = cls._attach(
            cls.task_a,
            "TIMELINE_AUTHORIZED_ATTACHMENT.txt",
        )
        cls.attachment_other = cls._attach(
            cls.task_a_other,
            "TIMELINE_OTHER_PROJECT_ATTACHMENT_SECRET.txt",
        )
        cls.attachment_b = cls._attach(
            cls.task_b,
            "TIMELINE_CROSS_COMPANY_ATTACHMENT_SECRET.txt",
        )
        cls.env["mail.activity"].create(
            {
                "res_model_id": cls.env["ir.model"]._get_id("project.task"),
                "res_id": cls.task_a.id,
                "activity_type_id": cls.env.ref("mail.mail_activity_data_todo").id,
                "summary": "TIMELINE_AUTHORIZED_ACTIVITY",
                "user_id": cls.authorized_user.id,
            }
        )
        cls.env["sc.audit.log"].sudo().create(
            {
                "event_code": "TIMELINE_AUTHORIZED_AUDIT",
                "action": "timeline-test",
                "model": "project.task",
                "res_id": cls.task_a.id,
                "actor_uid": cls.env.user.id,
                "actor_login": cls.env.user.login,
                "reason": "authorized audit event",
                "company_id": cls.company_a.id,
                "project_id": cls.project_a.id,
            }
        )

    @classmethod
    def _create_user(cls, login, company, companies, extra_groups=None):
        groups = [cls.base_user, cls.project_read, *(extra_groups or [])]
        return cls.env["res.users"].with_context(no_reset_password=True).create(
            {
                "name": login,
                "login": login,
                "email": f"{login}@example.invalid",
                "company_id": company.id,
                "company_ids": [(6, 0, [row.id for row in companies])],
                "groups_id": [
                    (6, 0, [row.id for row in groups])
                ],
            }
        )

    @classmethod
    def _attach(cls, task, name):
        return cls.env["ir.attachment"].create(
            {
                "name": name,
                "type": "binary",
                "datas": base64.b64encode(b"timeline authorization evidence"),
                "mimetype": "text/plain",
                "res_model": "project.task",
                "res_id": task.id,
            }
        )

    def _env(self, user, company_ids):
        return self.env(
            user=user,
            context={
                **self.env.context,
                "allowed_company_ids": [row.id for row in company_ids],
                "tracking_disable": True,
            },
        )

    def _timeline(self, env, record_id, model="project.task", **params):
        return ChatterTimelineHandler(
            env,
            context={"trace_id": "timeline-authorization-proof"},
            payload={
                "params": {
                    "model": model,
                    "res_id": record_id,
                    "include_audit": True,
                    "limit": 120,
                    **params,
                }
            },
        ).handle()

    def _denial_observation(self, env, record_id):
        result = self._timeline(env, record_id)
        self.assertIsInstance(result, dict)
        serialized = json.dumps(result, ensure_ascii=False, sort_keys=True)
        for secret in (
            "TIMELINE_OTHER_PROJECT",
            "TIMELINE_CROSS_COMPANY",
        ):
            self.assertNotIn(secret, serialized)
        self.assertNotIn("items", result)
        self.assertNotIn("counts", result)
        return result

    @staticmethod
    def _count_without_leak(model, domain):
        try:
            return model.search_count(domain)
        except AccessError:
            return 0

    @staticmethod
    def _groups_without_leak(model, domain):
        try:
            return model.read_group(domain, ["id:count"], ["res_id"])
        except AccessError:
            return []

    def test_project_member_receives_timeline_without_audit(self):
        caller = self._env(
            self.authorized_user,
            [self.company_a],
        )
        data, _meta = self._timeline(caller, self.task_a.id)
        serialized = json.dumps(data, ensure_ascii=False)
        self.assertIn("TIMELINE_AUTHORIZED_MESSAGE", serialized)
        self.assertIn("TIMELINE_AUTHORIZED_ATTACHMENT", serialized)
        self.assertIn("TIMELINE_AUTHORIZED_ACTIVITY", serialized)
        self.assertNotIn("TIMELINE_AUTHORIZED_AUDIT", serialized)
        self.assertGreaterEqual(data["counts"]["messages"], 1)
        self.assertGreaterEqual(data["counts"]["attachments"], 1)
        self.assertGreaterEqual(data["counts"]["activities"], 1)
        self.assertEqual(data["counts"]["audit"], 0)
        self.assertFalse(
            [item for item in data["items"] if item.get("type") == "audit"]
        )
        self.assertEqual(data["auxiliary_authorities"], [])

        activity_item = next(item for item in data["items"] if item.get("type") == "activity")
        self.assertEqual((activity_item.get("activity") or {}).get("status"), "pending")
        self.assertEqual((activity_item.get("activity") or {}).get("status_label"), "待处理")

        admin_data, _admin_meta = self._timeline(
            self.env(
                context={
                    **self.env.context,
                    "allowed_company_ids": [
                        self.company_a.id,
                        self.company_b.id,
                    ],
                }
            ),
            self.task_b.id,
        )
        self.assertIn(
            "TIMELINE_CROSS_COMPANY_MESSAGE_SECRET",
            json.dumps(admin_data, ensure_ascii=False),
        )

    def test_executive_with_audit_capability_receives_audit(self):
        caller = self._env(
            self.audit_user,
            [self.company_a],
        )

        data, meta = self._timeline(caller, self.task_a.id)

        serialized = json.dumps(data, ensure_ascii=False)
        self.assertIn("TIMELINE_AUTHORIZED_AUDIT", serialized)
        self.assertGreaterEqual(data["counts"]["audit"], 1)
        self.assertEqual(data["auxiliary_authorities"], ["sc.audit.log"])
        self.assertEqual(meta["auxiliary_authorities"], ["sc.audit.log"])
        audit_item = next(item for item in data["items"] if item.get("type") == "audit")
        self.assertEqual(
            set((audit_item.get("audit") or {}).keys()),
            {"actor", "occurred_at", "event", "result"},
        )
        self.assertTrue(all((audit_item.get("audit") or {}).values()))
        self.assertNotIn("TIMELINE_AUTHORIZED_AUDIT", audit_item.get("title", ""))

    def test_authorized_user_can_still_explicitly_skip_audit(self):
        caller = self._env(
            self.audit_user,
            [self.company_a],
        )

        data, meta = ChatterTimelineHandler(
            caller,
            context={"trace_id": "timeline-audit-skip"},
            payload={
                "params": {
                    "model": "project.task",
                    "res_id": self.task_a.id,
                    "include_audit": False,
                    "limit": 120,
                }
            },
        ).handle()

        self.assertEqual(data["counts"]["audit"], 0)
        self.assertEqual(data["auxiliary_authorities"], [])
        self.assertEqual(meta["auxiliary_authorities"], [])

    def test_explicit_scopes_return_only_their_category_with_scope_totals(self):
        caller = self._env(
            self.audit_user,
            [self.company_a],
        )

        activity_data, _ = self._timeline(caller, self.task_a.id, scope="activity")
        todo_data, _ = self._timeline(caller, self.task_a.id, scope="todo")
        attachment_data, _ = self._timeline(caller, self.task_a.id, scope="attachments")
        audit_data, _ = self._timeline(caller, self.task_a.id, scope="audit")

        self.assertEqual(activity_data["scope"], "activity")
        self.assertEqual({item["type"] for item in activity_data["items"]}, {"message"})
        self.assertGreaterEqual(activity_data["counts"]["messages"], 1)
        self.assertEqual(activity_data["counts"]["total"], activity_data["counts"]["messages"])
        self.assertEqual({item["at_kind"] for item in activity_data["items"]}, {"occurred"})

        self.assertEqual(todo_data["scope"], "todo")
        self.assertEqual({item["type"] for item in todo_data["items"]}, {"activity"})
        self.assertGreaterEqual(todo_data["counts"]["activities"], 1)
        self.assertEqual({item["at_kind"] for item in todo_data["items"]}, {"due"})

        self.assertEqual(attachment_data["scope"], "attachments")
        self.assertEqual({item["type"] for item in attachment_data["items"]}, {"attachment"})
        self.assertGreaterEqual(attachment_data["counts"]["attachments"], 1)
        self.assertEqual({item["at_kind"] for item in attachment_data["items"]}, {"created"})

        self.assertEqual(audit_data["scope"], "audit")
        self.assertEqual({item["type"] for item in audit_data["items"]}, {"audit"})
        self.assertGreaterEqual(audit_data["counts"]["audit"], 1)
        self.assertEqual({item["at_kind"] for item in audit_data["items"]}, {"occurred"})

    def test_native_tracked_field_changes_reach_timeline(self):
        name_field = self.env["ir.model.fields"]._get(
            "project.task",
            "name",
        )
        message = self.env["mail.message"].sudo().create(
            {
                "model": "project.task",
                "res_id": self.task_a.id,
                "message_type": "notification",
                "subtype_id": self.env.ref("mail.mt_note").id,
                "body": "",
                "tracking_value_ids": [
                    (
                        0,
                        0,
                        {
                            "field_id": name_field.id,
                            "old_value_char": "Timeline tracking old task",
                            "new_value_char": "Timeline tracking new task",
                        },
                    )
                ],
            }
        )
        self.assertTrue(message.tracking_value_ids)
        caller = self._env(
            self.authorized_user,
            [self.company_a, self.company_b],
        )

        data, _meta = self._timeline(
            caller,
            self.task_a.id,
            model="project.task",
        )

        item = next(row for row in data["items"] if row.get("id") == message.id)
        self.assertEqual(item["typeLabel"], "字段变更")
        self.assertFalse(item["message"]["can_reply"])
        self.assertFalse(item["message"]["can_delete"])
        self.assertEqual(
            item["changes"],
            [
                {
                    "field": "name",
                    "label": name_field.field_description,
                    "old": "Timeline tracking old task",
                    "new": "Timeline tracking new task",
                }
            ],
        )

    def test_direct_id_unauthorized_and_nonexistent_are_equivalent(self):
        caller = self._env(
            self.same_company_denied_user,
            [self.company_a],
        )
        denied = self._denial_observation(caller, self.task_a_other.id)
        missing = self._denial_observation(caller, self.nonexistent_id)
        self.assertEqual(denied, missing)
        self.assertEqual(denied["code"], 404)
        self.assertEqual(denied["error"]["reason_code"], "NOT_FOUND")

    def test_cross_project_and_cross_company_records_are_hidden(self):
        authorized = self._env(self.authorized_user, [self.company_a])
        other_project = self._denial_observation(
            authorized,
            self.task_a_other.id,
        )
        cross_company = self._denial_observation(
            authorized,
            self.task_b.id,
        )
        nonexistent = self._denial_observation(
            authorized,
            self.nonexistent_id,
        )
        self.assertEqual(other_project, nonexistent)
        self.assertEqual(cross_company, nonexistent)

        company_b_user = self._env(
            self.cross_company_user,
            [self.company_b],
        )
        self.assertEqual(
            self._denial_observation(company_b_user, self.task_a.id),
            self._denial_observation(company_b_user, self.nonexistent_id),
        )

    def test_allowed_company_context_cannot_bypass_project_membership(self):
        expanded = self._env(
            self.authorized_user,
            [self.company_a, self.company_b],
        )
        self.assertEqual(
            self._denial_observation(expanded, self.task_b.id),
            self._denial_observation(expanded, self.nonexistent_id),
        )

    def test_message_attachment_and_aggregate_surfaces_do_not_leak(self):
        caller = self._env(
            self.same_company_denied_user,
            [self.company_a],
        )
        message_domain = [
            ("model", "=", "project.task"),
            ("res_id", "=", self.task_a_other.id),
        ]
        attachment_domain = [("id", "=", self.attachment_other.id)]
        self.assertEqual(
            self._count_without_leak(caller["mail.message"], message_domain),
            0,
        )
        self.assertEqual(
            self._groups_without_leak(caller["mail.message"], message_domain),
            [],
        )
        self.assertEqual(
            self._count_without_leak(
                caller["ir.attachment"],
                attachment_domain,
            ),
            0,
        )
        self.assertFalse(caller["project.task"].search([("id", "=", self.task_a_other.id)]))
        self.assertEqual(
            caller["project.task"].search_count(
                [("id", "in", [self.task_a.id, self.task_a_other.id])]
            ),
            0,
        )

    def _poll_events(self, env, last_event_id=0):
        return ChatterEventsPollHandler(
            env,
            context={"trace_id": "events-poll-authorization-proof"},
            payload={"params": {"last_event_id": last_event_id}},
        ).handle()

    def test_partner_channel_poll_returns_only_the_recipient_record_signal(self):
        self.authorized_user.sudo().write({"notification_type": "inbox"})
        self.env.flush_all()
        self.task_a.message_post(
            body="<p>POLL_RECIPIENT_AUTHORIZED</p>",
            subtype_xmlid="mail.mt_comment",
            partner_ids=[self.authorized_user.partner_id.id],
        )
        self.env.cr.precommit.run()

        caller = self._env(self.authorized_user, [self.company_a])
        data, meta = self._poll_events(caller)
        identities = {
            (signal["model"], signal["res_id"])
            for signal in data["signals"]
        }

        self.assertIn(("project.task", self.task_a.id), identities)
        self.assertNotIn("POLL_RECIPIENT_AUTHORIZED", json.dumps(data))
        self.assertEqual(meta["polled_channel_type"], "res.partner")
        self.assertGreater(data["cursor"], 0)

        repeated, _meta = self._poll_events(caller, data["cursor"])
        self.assertEqual(repeated["signals"], [])

    def test_partner_channel_poll_does_not_expose_another_users_record(self):
        self.authorized_user.sudo().write({"notification_type": "inbox"})
        self.env.flush_all()
        self.task_a.message_post(
            body="<p>POLL_RECIPIENT_ISOLATION</p>",
            subtype_xmlid="mail.mt_comment",
            partner_ids=[self.authorized_user.partner_id.id],
        )
        self.env.cr.precommit.run()

        for user, company in (
            (self.other_project_user, self.company_a),
            (self.cross_company_user, self.company_b),
        ):
            data, _meta = self._poll_events(self._env(user, [company]))
            identities = {
                (signal["model"], signal["res_id"])
                for signal in data["signals"]
            }
            self.assertNotIn(("project.task", self.task_a.id), identities)
            self.assertNotIn("POLL_RECIPIENT_ISOLATION", json.dumps(data))
