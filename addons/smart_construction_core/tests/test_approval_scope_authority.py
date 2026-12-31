"""Approval policy and personnel authority boundaries."""
import secrets

from odoo import fields
from odoo.exceptions import AccessError, UserError
from odoo.tests.common import tagged

from .business_case import BusinessTransactionCase


@tagged('post_install', '-at_install', 'approval_scope_authority')
class TestApprovalScopeAuthority(BusinessTransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env.user.write({'company_ids': [(4, cls.env.company.id)]})
        cls.role = cls.env.ref('smart_construction_core.group_sc_role_partner_manager')
        internal = cls.env.ref('base.group_user')
        cls.subject = cls.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'Synthetic approval subject', 'login': 'auth01_approval_subject',
            'company_id': cls.env.company.id, 'company_ids': [(6, 0, cls.env.company.ids)],
            'groups_id': [(6, 0, internal.ids)],
        })
        cls.manager = cls.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'Synthetic approval maintainer', 'login': 'auth01_approval_maintainer',
            'company_id': cls.env.company.id, 'company_ids': [(6, 0, cls.env.company.ids)],
            'groups_id': [(6, 0, (internal | cls.env.ref(
                'smart_construction_core.group_sc_cap_business_config_admin')).ids)],
        })
        cls.scope = cls.env.ref('smart_construction_core.approval_scope_partner_manager').with_user(cls.manager)

    def _wizard(self, login):
        return self.env['sc.approval.scope.user.wizard'].with_user(self.manager).create({
            'scope_id': self.scope.id, 'name': 'Synthetic approval wizard user',
            'login': login, 'password': secrets.token_urlsafe(24),
        })

    def test_scope_write_cannot_grant_or_revoke_groups(self):
        before = set(self.role.users.ids)
        self.assertFalse(self.scope.env.su)
        with self.assertRaises(UserError), self.cr.savepoint():
            self.scope.write({'user_ids': [(6, 0, self.subject.ids)]})
        self.assertEqual(set(self.role.users.ids), before)
        self.assertNotIn(self.role, self.subject.groups_id)

    def test_old_wizard_cannot_grant_existing_account(self):
        before = set(self.subject.groups_id.ids)
        with self.assertRaises(UserError), self.cr.savepoint():
            self._wizard(self.subject.login).action_create_user()
        self.assertEqual(set(self.subject.groups_id.ids), before)

    def test_old_wizard_cannot_create_account(self):
        login = 'auth01_approval_forbidden_new'
        with self.assertRaises(UserError), self.cr.savepoint():
            self._wizard(login).action_create_user()
        self.assertFalse(self.env['res.users'].search([('login', '=', login)]))

    def test_old_open_action_is_rejected(self):
        with self.assertRaises(UserError):
            self.scope.action_open_add_user_wizard()

    def test_projection_follows_explicit_system_role(self):
        roots = self.subject._sc_explicit_group_roots()
        self.subject.write({'groups_id': [(6, 0, sorted(roots | set(self.role.ids)))]})
        self.scope.invalidate_recordset(['user_ids'])
        self.assertIn(self.subject, self.scope.user_ids)
        self.subject.write({'groups_id': [(6, 0, sorted(roots))]})
        self.scope.invalidate_recordset(['user_ids'])
        self.assertNotIn(self.subject, self.scope.user_ids)


    def test_scope_labels_identify_approval_qualification_not_business_role_alias(self):
        Policy = self.env["sc.approval.policy"].sudo()
        labels = dict(Policy._selection_approval_scope())
        scopes = self.env["sc.approval.scope"].sudo().with_context(
            active_test=False
        ).search([])
        self.assertEqual(len(scopes), 17)
        self.assertEqual(
            {scope.scope_key: scope.name for scope in scopes},
            labels,
        )
        self.assertEqual(labels["business_admin"], "配置审批执行人")
        self.assertEqual(labels["project_manager"], "项目经理审批资格")
        self.assertEqual(labels["cost_manager"], "成本审核人")
        project_scope = self.env.ref(
            "smart_construction_core.approval_scope_project_manager"
        ).sudo()
        self.assertEqual(
            project_scope.group_id,
            self.env.ref("smart_construction_core.group_sc_cap_project_manager"),
        )

    def test_shared_product_policy_is_read_only_and_company_override_wins(self):
        Policy = self.env["sc.approval.policy"]
        Step = self.env["sc.approval.step"]
        actor_policy = Policy.with_user(self.manager).with_company(self.env.company)
        actor_step = Step.with_user(self.manager).with_company(self.env.company)
        shared = self.env.ref(
            "smart_construction_core.approval_policy_project_contract"
        ).sudo()
        self.assertFalse(shared.company_id)
        shared_step = shared.step_ids
        shared_before = shared.read([
            "name", "company_id", "approval_required", "mode", "sequence",
        ])
        shared_step_before = shared_step.read([
            "name", "active", "approval_scope_key", "approve_group_id", "sequence",
        ])

        with self.assertRaises(UserError), self.cr.savepoint():
            shared.with_user(self.manager).write({"name": "不得改写产品默认规则"})
        with self.assertRaises(UserError), self.cr.savepoint():
            shared_step.with_user(self.manager).write({"name": "不得改写产品默认步骤"})
        with self.assertRaises(UserError), self.cr.savepoint():
            actor_policy.create({
                "name": "不得创建共享规则",
                "code": "approval_scope_authority_shared",
                "target_model": "construction.contract",
                "company_id": False,
                "approval_required": False,
                "mode": "none",
            })
        with self.assertRaises(UserError), self.cr.savepoint():
            shared.with_user(self.manager).unlink()
        self.assertEqual(
            shared.read([
                "name", "company_id", "approval_required", "mode", "sequence",
            ]),
            shared_before,
        )
        self.assertEqual(
            shared_step.read([
                "name", "active", "approval_scope_key", "approve_group_id", "sequence",
            ]),
            shared_step_before,
        )

        company_policy = actor_policy.create({
            "name": "企业项目合同审批",
            "code": "approval_scope_authority_company_override",
            "target_model": "construction.contract",
            "company_id": self.env.company.id,
            "approval_required": True,
            "mode": "single",
        })
        actor_step.create({
            "policy_id": company_policy.id,
            "name": "合同审核",
            "approval_scope_key": "contract_manager",
            "sequence": 10,
        })
        self.assertEqual(
            Policy.get_active_policy("construction.contract", company=self.env.company),
            company_policy,
        )
        self.assertEqual(
            shared.read([
                "name", "company_id", "approval_required", "mode", "sequence",
            ]),
            shared_before,
        )

        batch_before = (shared | company_policy).read(["sequence"])
        with self.assertRaises(UserError), self.cr.savepoint():
            Policy.with_user(self.manager).browse(
                (shared | company_policy).ids
            ).write({"sequence": 999})
        self.assertEqual(
            (shared | company_policy).read(["sequence"]),
            batch_before,
        )

        company_b = self.env["res.company"].create({
            "name": "Synthetic approval company B",
        })
        self.register_business_company(
            company_b,
            tenant_key="pc04-approval-company-b",
        )
        manager_b = self.env["res.users"].with_context(no_reset_password=True).create({
            "name": "Synthetic company B approval admin",
            "login": "auth01_company_b_approval_admin",
            "company_id": company_b.id,
            "company_ids": [fields.Command.set(company_b.ids)],
            "groups_id": [fields.Command.set((
                self.env.ref("base.group_user")
                | self.env.ref(
                    "smart_construction_core.group_sc_cap_business_config_admin"
                )
            ).ids)],
        })
        company_b_ctx = {
            "allowed_company_ids": company_b.ids,
            "company_id": company_b.id,
        }
        manager_b_env = self.env(
            user=manager_b.id,
            context=company_b_ctx,
            su=False,
        )
        self.assertEqual(manager_b_env.companies, company_b)
        self.assertEqual(
            manager_b_env.user._sc_data_company_ids(),
            company_b.ids,
        )
        manager_b_policy = Policy.with_user(manager_b).with_context(**company_b_ctx)
        shared_snapshot = shared.read([
            "name", "company_id", "approval_required", "mode", "sequence",
        ])
        self.assertEqual(
            manager_b_policy.get_active_policy(
                "construction.contract",
                company=company_b,
            ),
            shared,
        )
        self.assertEqual(
            Policy.with_user(self.manager).with_company(self.env.company).get_active_policy(
                "construction.contract",
                company=self.env.company,
            ),
            company_policy,
        )

        company_policy.with_user(self.manager).with_company(self.env.company).write({
            "mode": "linear",
            "sequence": 55,
        })
        self.assertEqual(
            manager_b_policy.get_active_policy(
                "construction.contract",
                company=company_b,
            ),
            shared,
        )
        self.assertEqual(
            shared.read([
                "name", "company_id", "approval_required", "mode", "sequence",
            ]),
            shared_snapshot,
        )
        with self.assertRaises(AccessError), self.cr.savepoint():
            company_policy.with_user(manager_b).with_context(**company_b_ctx).read([
                "name",
            ])
        with self.assertRaises(AccessError), self.cr.savepoint():
            company_policy.with_user(manager_b).with_context(**company_b_ctx).write({
                "sequence": 77,
            })
        self.assertEqual(company_policy.sequence, 55)

    def test_live_review_keeps_original_definition_and_rechecks_reviewer_authority(self):
        Policy = self.env["sc.approval.policy"]
        internal = self.env.ref("base.group_user")
        old_user = self.env["res.users"].with_context(no_reset_password=True).create({
            "name": "Synthetic original approval reviewer",
            "login": "auth01_original_reviewer",
            "company_id": self.env.company.id,
            "company_ids": [fields.Command.set(self.env.company.ids)],
            "groups_id": [fields.Command.set((
                internal
                | self.env.ref("smart_construction_core.group_sc_cap_executive_approver")
                | self.env.ref("smart_construction_core.group_sc_cap_project_user")
            ).ids)],
        })
        new_user = self.env["res.users"].with_context(no_reset_password=True).create({
            "name": "Synthetic replacement approval reviewer",
            "login": "auth01_replacement_reviewer",
            "company_id": self.env.company.id,
            "company_ids": [fields.Command.set(self.env.company.ids)],
            "groups_id": [fields.Command.set((
                internal
                | self.env.ref("smart_construction_core.group_sc_cap_finance_manager")
            ).ids)],
        })
        policy = Policy.sudo().create({
            "name": "审批中规则修订检查",
            "code": "approval_scope_authority_live_definition",
            "target_model": "project.project",
            "company_id": self.env.company.id,
            "approval_required": True,
            "mode": "single",
            "step_ids": [fields.Command.create({
                "name": "原审批步骤",
                "approval_scope_key": "executive",
            })],
        })
        step = policy.step_ids
        old_definition = step.tier_definition_id
        project = self.env["project.project"].sudo().create({
            "name": "审批中项目",
            "company_id": self.env.company.id,
        })
        first_review = project.request_validation()
        self.assertEqual(first_review.definition_id, old_definition)
        old_snapshot = old_definition.read([
            "name",
            "reviewer_group_id",
            "definition_domain",
            "approve_sequence",
            "server_action_id",
            "rejected_server_action_id",
        ])

        step.write({
            "name": "新审批步骤",
            "approval_scope_key": "finance_manager",
        })
        new_definition = step.tier_definition_id
        self.assertNotEqual(new_definition, old_definition)
        self.assertEqual(
            old_definition.read([
                "name",
                "reviewer_group_id",
                "definition_domain",
                "approve_sequence",
                "server_action_id",
                "rejected_server_action_id",
            ]),
            old_snapshot,
        )
        self.assertEqual(first_review.definition_id, old_definition)
        self.assertEqual(
            first_review.reviewer_group_id,
            self.env.ref("smart_construction_core.group_sc_cap_executive_approver"),
        )
        self.assertIn(old_user, first_review.reviewer_ids)
        self.assertNotIn(new_user, first_review.reviewer_ids)
        self.assertEqual(
            new_definition.reviewer_group_id,
            self.env.ref("smart_construction_core.group_sc_cap_finance_manager"),
        )

        second_project = self.env["project.project"].sudo().create({
            "name": "审批中项目（新规则）",
            "company_id": self.env.company.id,
        })
        second_review = second_project.request_validation()
        self.assertEqual(second_review.definition_id, new_definition)
        self.assertEqual(
            second_review.reviewer_group_id,
            self.env.ref("smart_construction_core.group_sc_cap_finance_manager"),
        )
        self.assertIn(new_user, second_review.reviewer_ids)

        old_user.write({
            "groups_id": [fields.Command.unlink(
                self.env.ref("smart_construction_core.group_sc_cap_executive_approver").id
            )],
        })
        status_before = first_review.status
        with self.assertRaises(UserError), self.cr.savepoint():
            project.with_user(old_user).validate_tier()
        first_review.invalidate_recordset()
        self.assertEqual(first_review.status, status_before)

    def test_runtime_view_declares_readonly_without_grant_actions(self):
        from lxml import etree
        fields = self.scope.fields_get(['user_ids'])
        self.assertTrue(fields['user_ids']['readonly'])
        view = self.env.ref('smart_construction_core.view_sc_approval_scope_form')
        arch = etree.fromstring(self.scope.get_view(view_id=view.id, view_type='form')['arch'])
        users = arch.xpath("//field[@name='user_ids']")
        self.assertEqual(len(users), 1)
        self.assertEqual(users[0].get('readonly'), '1')
        self.assertFalse(arch.xpath("//button[@name='action_open_add_user_wizard']"))
        wizard = self.env['sc.approval.scope.user.wizard'].with_user(self.manager)
        view = self.env.ref('smart_construction_core.view_sc_approval_scope_user_wizard_form')
        arch = etree.fromstring(wizard.get_view(view_id=view.id, view_type='form')['arch'])
        self.assertFalse(arch.xpath("//button[@name='action_create_user']"))
        self.assertFalse(arch.xpath("//field[@name='password']"))
