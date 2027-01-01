"""Real-principal delivery of sc.dictionary startup scope, not source text.

The startup contract is built per principal, so a company-level dictionary row
is delivered only to a principal whose data-space authority includes that
company. These cases exercise the one scope vocabulary through the startup
helper with real users and real registrations; no source token is treated as
proof of behaviour.
"""
import os
from unittest.mock import patch

from odoo import Command, SUPERUSER_ID
from odoo.tests.common import TransactionCase, tagged

from odoo.addons.smart_core.core.system_init_dictionary_data_helper import (
    apply_dictionary_startup_data,
)
from odoo.addons.smart_core.tests.platform_company_test_support import license_multi_company

from ..core_extension_system_init_rows import (
    build_home_block_contract_rows,
    build_role_entry_contract_rows,
)


@tagged('post_install', '-at_install', 'dictionary_scope_delivery')
class TestDictionaryScopeDelivery(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.maintenance_secret = 'd' * 64
        maintenance = patch.dict(
            os.environ, {'SC_TENANT_PAYLOAD_MAINTENANCE_CAPABILITY': cls.maintenance_secret}
        )
        maintenance.start()
        cls.addClassCleanup(maintenance.stop)
        cls.Registration = cls.env['sc.tenant.company.registration'].with_user(
            SUPERUSER_ID
        ).with_context(
            sc_tenant_payload_import=True,
            sc_tenant_payload_maintenance_capability=cls.maintenance_secret,
        )
        cls.demo = cls.Registration._create_non_customer_space(
            tenant_key='dict-scope-demo', purpose='demo', company_name='Dict scope demo'
        )
        cls.customer_company = cls.env['res.company'].create({'name': 'Dict scope customer'})
        cls.customer_registration = cls.Registration.with_context(
            sc_tenant_payload_import=True
        ).create({
            'tenant_key': 'dict-scope-customer',
            'company_id': cls.customer_company.id,
            'source_module': 'dictionary_scope_unit',
            'source_external_key': 'unit-customer',
        })
        cls.second_customer_company = cls.env['res.company'].create({
            'name': 'Dict scope second customer'
        })
        cls.second_customer_registration = cls.Registration.with_context(
            sc_tenant_payload_import=True
        ).create({
            'tenant_key': 'dict-scope-customer-second',
            'company_id': cls.second_customer_company.id,
            'source_module': 'dictionary_scope_unit',
            'source_external_key': 'unit-customer-second',
        })
        license_multi_company(
            cls.env,
            cls.customer_company | cls.second_customer_company,
        )
        cls.unregistered_company = cls.env['res.company'].create({'name': 'Dict scope unregistered'})

        Dictionary = cls.env['sc.dictionary'].sudo()
        cls.rows = {
            'global': Dictionary.create({
                'name': 'Global entry', 'code': 'dsl.global.entry', 'type': 'role_entry',
                'scope_type': 'global', 'value_json': {'entry_type': 'menu'}, 'sequence': 10,
            }),
            'role': Dictionary.create({
                'name': 'Role entry', 'code': 'dsl.role.entry', 'type': 'role_entry',
                'scope_type': 'role', 'scope_ref': 'pm',
                'company_id': cls.customer_company.id,
                'value_json': {'entry_type': 'menu'}, 'sequence': 20,
            }),
            'demo_role': Dictionary.create({
                'name': 'Demo role entry', 'code': 'dsl.demo.role.entry',
                'type': 'role_entry', 'scope_type': 'role', 'scope_ref': 'pm',
                'company_id': cls.demo.company_id.id,
                'value_json': {'entry_type': 'menu'}, 'sequence': 25,
            }),
            'demo_qa_role': Dictionary.create({
                'name': 'Demo QA role entry', 'code': 'dsl.demo.qa.role.entry',
                'type': 'role_entry', 'scope_type': 'role', 'scope_ref': 'qa',
                'company_id': cls.demo.company_id.id,
                'value_json': {'entry_type': 'menu'}, 'sequence': 26,
            }),
            'customer': Dictionary.create({
                'name': 'Customer company entry', 'code': 'dsl.customer.entry',
                'type': 'role_entry', 'scope_type': 'company',
                'scope_ref': str(cls.customer_company.id),
                'value_json': {'entry_type': 'menu'}, 'sequence': 30,
            }),
            'demo': Dictionary.create({
                'name': 'Demo company entry', 'code': 'dsl.demo.entry', 'type': 'role_entry',
                'scope_type': 'company', 'scope_ref': str(cls.demo.company_id.id),
                'value_json': {'entry_type': 'menu'}, 'sequence': 40,
            }),
            'unregistered': Dictionary.create({
                'name': 'Unregistered company entry', 'code': 'dsl.unregistered.entry',
                'type': 'role_entry', 'scope_type': 'company',
                'scope_ref': str(cls.unregistered_company.id),
                'value_json': {'entry_type': 'menu'}, 'sequence': 50,
            }),
            'global_block': Dictionary.create({
                'name': 'Global block', 'code': 'dsl.global.block', 'type': 'home_block',
                'scope_type': 'global', 'value_json': {'is_enabled': True}, 'sequence': 10,
            }),
            'customer_block': Dictionary.create({
                'name': 'Customer block', 'code': 'dsl.customer.block', 'type': 'home_block',
                'scope_type': 'company', 'scope_ref': str(cls.customer_company.id),
                'value_json': {'is_enabled': True}, 'sequence': 20,
            }),
            'blank_ref_block': Dictionary.create({
                'name': 'Blank reference block', 'code': 'dsl.blank.block', 'type': 'home_block',
                'scope_type': 'company', 'scope_ref': False,
                'value_json': {'is_enabled': True}, 'sequence': 30,
            }),
        }
        # New writes normalize a blank company reference. Preserve one legacy
        # database row through SQL so delivery still proves it is withheld.
        cls.env.cr.execute(
            """
            UPDATE sc_dictionary
               SET scope_ref = NULL, company_id = NULL
             WHERE id = %s
            """,
            (cls.rows['blank_ref_block'].id,),
        )

        cls.orphan_user = cls.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'Dict scope orphan user', 'login': 'dict-scope-orphan-user',
            'company_id': cls.unregistered_company.id,
            'company_ids': [Command.set([cls.unregistered_company.id])],
            'groups_id': [Command.set([cls.env.ref('base.group_user').id])],
        })
        cls.customer_user = cls.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'Dict scope customer user', 'login': 'dict-scope-customer-user',
            'company_id': cls.customer_company.id,
            'company_ids': [Command.set([cls.customer_company.id])],
            'groups_id': [Command.set([cls.env.ref('base.group_user').id])],
        })
        cls.non_customer_user = cls.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'Dict scope non customer user', 'login': 'dict-scope-non-customer-user',
            'company_id': cls.demo.company_id.id,
            'company_ids': [Command.set([cls.demo.company_id.id])],
            'groups_id': [Command.set([
                cls.env.ref('base.group_user').id,
                cls.env.ref('smart_core.group_smart_core_non_customer_data_user').id,
            ])],
        })

    def principal_env(self, user, current_company=None):
        allowed = list(user.company_ids.ids)
        if current_company:
            allowed = [
                current_company.id,
                *[company_id for company_id in allowed if company_id != current_company.id],
            ]
        context = dict(self.env.context, allowed_company_ids=allowed)
        return self.env(user=user, context=context)

    def delivered_role_entries(self, data):
        return {
            group.get('role_code'): sorted(
                entry.get('entry_key') for entry in group.get('entries') or []
            )
            for group in data.get('role_entries') or []
        }

    def delivered_home_blocks(self, data):
        return {
            group.get('role_code'): sorted(group.get('blocks') or [])
            for group in data.get('home_blocks') or []
        }

    def meta(self, data):
        return data.get('dictionary_data_meta') or {}

    def insert_legacy_scope_row(self):
        """A scope value the selection no longer offers, as legacy rows carry it."""
        self.env.cr.execute(
            """
            INSERT INTO sc_dictionary
                (name, code, type, scope_type, scope_ref, value_json, sequence, active)
            VALUES
                ('Legacy scope entry', 'dsl.legacy.entry', 'role_entry', 'tenant', 'acme',
                 '{}'::jsonb, 70, true)
            """
        )

    def startup_data(self, user):
        return apply_dictionary_startup_data(self.principal_env(user), {})

    def test_customer_principal_receives_only_its_own_company_scope(self):
        data = self.startup_data(self.customer_user)
        entries = self.delivered_role_entries(data)
        self.assertEqual(
            entries.get('__global__'), ['dsl.customer.entry', 'dsl.global.entry'])
        self.assertEqual(entries.get('pm'), ['dsl.role.entry'])
        shipped = [key for keys in entries.values() for key in keys]
        self.assertNotIn('dsl.demo.entry', shipped)
        self.assertNotIn('dsl.unregistered.entry', shipped)
        self.assertEqual(
            self.delivered_home_blocks(data).get('__global__'),
            ['dsl.customer.block', 'dsl.global.block'],
        )
        meta = self.meta(data)
        self.assertEqual(
            meta.get('withheld_scope_counts'),
            {
                'company:missing_reference': 1,
                'company:unauthorized_company': 2,
                'role:unauthorized_company': 2,
            },
        )
        self.assertEqual(meta.get('undelivered_scope_counts'), {})
        self.assertEqual(
            meta.get('company_scope_authority'),
            {'source': 'res_users_sc_data_company_ids', 'authorized_company_count': 1},
        )
        self.assertEqual(meta.get('delivered_scopes'), ['global', 'company', 'role'])

    def test_non_customer_principal_receives_only_the_demo_space(self):
        data = self.startup_data(self.non_customer_user)
        entries = self.delivered_role_entries(data)
        self.assertEqual(entries.get('__global__'), ['dsl.demo.entry', 'dsl.global.entry'])
        shipped = [key for keys in entries.values() for key in keys]
        self.assertNotIn('dsl.customer.entry', shipped)
        self.assertEqual(entries.get('pm'), ['dsl.demo.role.entry'])
        self.assertEqual(entries.get('qa'), ['dsl.demo.qa.role.entry'])
        self.assertEqual(
            self.delivered_home_blocks(data).get('__global__'), ['dsl.global.block'])
        self.assertEqual(
            self.meta(data).get('withheld_scope_counts'),
            {
                'company:missing_reference': 1,
                'company:unauthorized_company': 3,
                'role:unauthorized_company': 1,
            },
        )

    def test_company_delivery_follows_the_registration_not_the_scope_name(self):
        self.customer_registration.with_context(sc_tenant_payload_import=True).write(
            {'active': False})
        data = self.startup_data(self.customer_user)
        entries = self.delivered_role_entries(data)
        self.assertEqual(entries.get('__global__'), ['dsl.global.entry'])
        self.assertEqual(
            self.meta(data).get('withheld_scope_counts'),
            {
                'company:missing_reference': 1,
                'company:unauthorized_company': 4,
                'role:unauthorized_company': 3,
            },
        )
        self.assertEqual(
            self.meta(data).get('company_scope_authority').get('authorized_company_count'), 0)

    def test_inactive_registration_cannot_crowd_out_global_home_blocks(self):
        self.env['sc.dictionary'].sudo().create([
            {
                'name': 'Early company block %03d' % index,
                'code': 'dsl.inactive.block.%03d' % index,
                'type': 'home_block',
                'scope_type': 'company',
                'scope_ref': str(self.customer_company.id),
                'company_id': self.customer_company.id,
                'value_json': {'is_enabled': True},
                'sequence': 1,
            }
            for index in range(205)
        ])
        self.customer_registration.with_context(sc_tenant_payload_import=True).write({'active': False})
        principal = self.principal_env(self.customer_user)
        self.assertEqual(principal.company, self.customer_company)
        startup = apply_dictionary_startup_data(principal, {})
        self.assertEqual(self.meta(startup)['company_scope_authority']['authorized_company_count'], 0)
        for producer, groups in (
            ('startup', startup.get('home_blocks') or []),
            ('industry', build_home_block_contract_rows(principal)),
        ):
            with self.subTest(producer=producer):
                blocks = [block for group in groups for block in group.get('blocks') or []]
                self.assertIn('dsl.global.block', blocks)
                self.assertFalse(any(block.startswith('dsl.inactive.block.') for block in blocks))

    def test_a_legacy_scope_without_a_delivery_meaning_is_counted_not_published(self):
        self.insert_legacy_scope_row()
        data = self.startup_data(self.customer_user)
        entries = self.delivered_role_entries(data)
        self.assertEqual(
            entries.get('__global__'), ['dsl.customer.entry', 'dsl.global.entry'])
        shipped = [key for keys in entries.values() for key in keys]
        self.assertNotIn('dsl.legacy.entry', shipped)
        self.assertEqual(self.meta(data).get('undelivered_scope_counts'), {'tenant': 1})

    def test_a_principal_with_no_registered_company_gets_no_company_row(self):
        data = self.startup_data(self.orphan_user)
        entries = self.delivered_role_entries(data)
        self.assertEqual(entries.get('__global__'), ['dsl.global.entry'])
        self.assertEqual(self.delivered_home_blocks(data).get('__global__'), ['dsl.global.block'])
        self.assertEqual(
            self.meta(data).get('withheld_scope_counts'),
            {
                'company:missing_reference': 1,
                'company:unauthorized_company': 4,
                'role:unauthorized_company': 3,
            },
        )
        self.assertEqual(
            self.meta(data).get('company_scope_authority'),
            {'source': 'res_users_sc_data_company_ids', 'authorized_company_count': 0},
        )

    def test_other_company_rows_do_not_starve_the_authorized_delivery_limit(self):
        self.env['sc.dictionary'].sudo().create([
            {
                'name': 'Crowded demo row %s' % index,
                'code': 'dsl.crowded.demo.%03d' % index,
                'type': 'role_entry',
                'scope_type': 'company',
                'scope_ref': str(self.demo.company_id.id),
                'value_json': {'entry_type': 'menu', 'is_enabled': True},
                'sequence': 1,
            }
            for index in range(205)
        ])

        data = self.startup_data(self.customer_user)
        entries = self.delivered_role_entries(data)
        self.assertEqual(entries.get('pm'), ['dsl.role.entry'])
        self.assertIn('dsl.customer.entry', entries.get('__global__') or [])

        extension_entries = [
            entry.get('entry_key')
            for group in build_role_entry_contract_rows(self.principal_env(self.customer_user))
            for entry in group.get('entries') or []
        ]
        self.assertIn('dsl.role.entry', extension_entries)
        self.assertIn('dsl.customer.entry', extension_entries)

    def test_same_role_code_from_two_authorized_companies_keeps_distinct_owners(self):
        shared_code = 'dsl.shared.multi.company'
        shared_scope = 'pm'
        Dictionary = self.env['sc.dictionary'].sudo()
        first = Dictionary.create({
            'name': 'Shared config company one',
            'code': shared_code,
            'type': 'role_entry',
            'scope_type': 'role',
            'scope_ref': shared_scope,
            'company_id': self.customer_company.id,
            'value_json': {'entry_type': 'menu', 'is_enabled': True},
            'sequence': 30,
        })
        second = Dictionary.create({
            'name': 'Shared config company two',
            'code': shared_code,
            'type': 'role_entry',
            'scope_type': 'role',
            'scope_ref': shared_scope,
            'company_id': self.second_customer_company.id,
            'value_json': {'entry_type': 'action', 'is_enabled': True},
            'sequence': 30,
        })
        multi_user = self.env['res.users'].sudo().with_context(
            no_reset_password=True
        ).create({
            'name': 'Dict scope two-company user',
            'login': 'dict-scope-two-company-user',
            'company_id': self.customer_company.id,
            'company_ids': [Command.set([
                self.customer_company.id,
                self.second_customer_company.id,
            ])],
            'groups_id': [Command.set([
                self.env.ref('base.group_user').id,
                self.env.ref('base.group_multi_company').id,
            ])],
        })
        principal = self.principal_env(multi_user)

        startup_groups = [
            group
            for group in apply_dictionary_startup_data(principal, {}).get('role_entries') or []
            if group.get('role_code') == shared_scope
            and any(
                entry.get('entry_key') == shared_code
                for entry in group.get('entries') or []
            )
        ]
        self.assertEqual(
            {group.get('company_id') for group in startup_groups},
            {first.company_id.id, second.company_id.id},
        )
        self.assertEqual(len(startup_groups), 2)

        extension_groups = [
            group
            for group in build_role_entry_contract_rows(principal)
            if group.get('role_code') == shared_scope
            and any(
                entry.get('entry_key') == shared_code
                for entry in group.get('entries') or []
            )
        ]
        self.assertEqual(
            {group.get('company_id') for group in extension_groups},
            {first.company_id.id, second.company_id.id},
        )
        self.assertEqual(len(extension_groups), 2)

    def test_company_home_blocks_follow_current_company_and_are_deduplicated(self):
        Dictionary = self.env['sc.dictionary'].sudo()
        rows = (
            ('dsl.home.current.a', self.customer_company, True, 100),
            ('dsl.home.current.a', self.second_customer_company, False, 100),
            ('dsl.home.current.b', self.customer_company, False, 100),
            ('dsl.home.current.b', self.second_customer_company, True, 0),
            ('dsl.home.current.both', self.customer_company, True, 100),
            ('dsl.home.current.both', self.second_customer_company, True, 0),
        )
        for block_code, company, enabled, sequence in rows:
            Dictionary.create({
                'name': '%s %s' % (block_code, company.id),
                'code': block_code,
                'type': 'home_block',
                'scope_type': 'company',
                'scope_ref': str(company.id),
                'company_id': company.id,
                'value_json': {'is_enabled': enabled},
                'sequence': sequence,
            })
        Dictionary.create([
            {
                'name': 'High-priority company B home block %03d' % index,
                'code': 'dsl.home.crowd.b.%03d' % index,
                'type': 'home_block',
                'scope_type': 'company',
                'scope_ref': str(self.second_customer_company.id),
                'company_id': self.second_customer_company.id,
                'value_json': {'is_enabled': True},
                'sequence': 1,
            }
            for index in range(205)
        ])
        multi_user = self.env['res.users'].sudo().with_context(
            no_reset_password=True
        ).create({
            'name': 'Dict scope home switcher',
            'login': 'dict-scope-home-switcher',
            'company_id': self.customer_company.id,
            'company_ids': [Command.set([
                self.customer_company.id,
                self.second_customer_company.id,
            ])],
            'groups_id': [Command.set([
                self.env.ref('base.group_user').id,
                self.env.ref('base.group_multi_company').id,
            ])],
        })

        for company, included, excluded in (
            (self.customer_company, 'dsl.home.current.a', 'dsl.home.current.b'),
            (self.second_customer_company, 'dsl.home.current.b', 'dsl.home.current.a'),
        ):
            with self.subTest(company=company.name):
                principal = self.principal_env(multi_user, company)
                startup_blocks = [
                    block
                    for group in apply_dictionary_startup_data(principal, {}).get('home_blocks') or []
                    for block in group.get('blocks') or []
                ]
                self.assertIn(included, startup_blocks)
                self.assertNotIn(excluded, startup_blocks)
                self.assertEqual(startup_blocks.count('dsl.home.current.both'), 1)

                extension_blocks = [
                    block
                    for group in build_home_block_contract_rows(principal)
                    for block in group.get('blocks') or []
                ]
                self.assertIn(included, extension_blocks)
                self.assertNotIn(excluded, extension_blocks)
                self.assertEqual(extension_blocks.count('dsl.home.current.both'), 1)

    def test_both_producers_apply_the_same_dictionary_limit_order(self):
        Dictionary = self.env['sc.dictionary'].sudo()
        created = Dictionary.create([
            {
                'name': 'Same sequence row %03d' % index,
                'code': 'dsl.limit.order.%03d' % index,
                'type': 'role_entry',
                'scope_type': 'role',
                'scope_ref': 'pm',
                'company_id': self.customer_company.id,
                'value_json': {'entry_type': 'menu', 'is_enabled': True},
                'sequence': 500,
            }
            for index in range(201)
        ])
        principal = self.principal_env(self.customer_user)

        startup_codes = {
            entry.get('entry_key')
            for group in apply_dictionary_startup_data(principal, {}).get('role_entries') or []
            for entry in group.get('entries') or []
            if str(entry.get('entry_key') or '').startswith('dsl.limit.order.')
        }
        extension_codes = {
            entry.get('entry_key')
            for group in build_role_entry_contract_rows(principal)
            for entry in group.get('entries') or []
            if str(entry.get('entry_key') or '').startswith('dsl.limit.order.')
        }

        self.assertEqual(startup_codes, extension_codes)
        self.assertTrue(startup_codes)
        self.assertNotIn(created[-1].code, startup_codes)
