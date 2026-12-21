#!/usr/bin/env python3
from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from scripts.ops import platform_namespace_register as entry


def environ(**values):
    result = {
        entry.CONFIRM_ENV: entry.CONFIRM_VALUE,
        entry.OPERATION_ENV: "register",
        entry.CONTROL_DB_ENV: "sc_platform_control_rehearsal",
        entry.NAMESPACE_ID_ENV: "ns_000000000101",
        entry.ALIAS_ENV: "lifecycle-rehearsal",
        entry.DISPLAY_NAME_ENV: "Lifecycle Rehearsal Tenant",
        entry.DUTY_KEY_ENV: "tenant_lifecycle_rehearsal",
        entry.AUDIENCE_ENV: "tenant",
        entry.DATABASE_ENV: "sc_tenant_lifecycle_rehearsal",
        entry.TENANT_KEY_ENV: "lifecycle-rehearsal-only",
        entry.REASON_ENV: "isolated namespace enrollment rehearsal",
    }
    result.update(values)
    return result


class PlatformNamespaceRegisterTests(unittest.TestCase):
    def test_valid_tenant_request(self):
        request = entry.resolve_request(environ())
        self.assertEqual(request["namespace_id"], "ns_000000000101")
        self.assertEqual(request["tenant_key"], "lifecycle-rehearsal-only")

    def test_customer_namespace_activation_honors_business_opening_gate(self):
        values = environ(**{entry.OPERATION_ENV: "activate"})
        request = entry.resolve_request(values)
        record = Mock(lifecycle_state="provisioned")
        registration = record._registration.return_value
        record._assert_business_opening_before_activation.side_effect = RuntimeError("opening required")
        namespace_model = Mock()
        namespace_model.sudo.return_value = namespace_model
        namespace_model.search.return_value = record
        model_map = {
            "sc.platform.namespace": namespace_model,
            "sc.platform.namespace.alias": Mock(),
            "sc.platform.database.registration": Mock(),
        }

        class Environment(dict):
            cr = SimpleNamespace(dbname=request["control_database"])

        with patch.object(entry, "identity_matches", return_value=True), \
             patch.object(entry, "_record_dict", return_value={}):
            with self.assertRaisesRegex(RuntimeError, "opening required"):
                entry._run_operation(Environment(model_map), values, Mock())
        record._assert_business_opening_before_activation.assert_called_once_with(registration)
        record.write.assert_not_called()

    def test_confirmation_is_required(self):
        values = environ()
        values.pop(entry.CONFIRM_ENV)
        with self.assertRaisesRegex(entry.NamespaceRegistrationError, "CONFIRMATION"):
            entry.resolve_request(values)

    def test_invalid_operation_and_identity_fields_are_rejected(self):
        for field, value in (
            (entry.OPERATION_ENV, "drop"),
            (entry.NAMESPACE_ID_ENV, "demo"),
            (entry.ALIAS_ENV, "Bad Alias"),
            (entry.DUTY_KEY_ENV, "Tenant-Duty"),
            (entry.DUTY_KEY_ENV, "tenant"),
            (entry.AUDIENCE_ENV, "admin"),
            (entry.DATABASE_ENV, "../postgres"),
        ):
            with self.subTest(field=field), self.assertRaises(entry.NamespaceRegistrationError):
                entry.resolve_request(environ(**{field: value}))

    def test_tenant_key_rules_depend_on_audience(self):
        with self.assertRaisesRegex(entry.NamespaceRegistrationError, "TENANT_KEY_REQUIRED"):
            entry.resolve_request(environ(**{entry.TENANT_KEY_ENV: ""}))
        with self.assertRaisesRegex(entry.NamespaceRegistrationError, "PLATFORM_TENANT"):
            entry.resolve_request(environ(**{
                entry.AUDIENCE_ENV: "platform-admin",
                entry.TENANT_KEY_ENV: "lifecycle-rehearsal-only",
            }))

    def test_identity_matching_requires_alias_and_control_fields(self):
        request = entry.resolve_request(environ())
        record = {
            "namespace_id": request["namespace_id"],
            "database_name": request["database"],
            "duty_key": request["duty_key"],
            "audience": request["audience"],
            "tenant_key": request["tenant_key"],
            "alias_ids": [{
                "alias": request["alias"],
                "alias_kind": "path",
                "is_primary": True,
                "retired_at": False,
            }],
        }
        self.assertTrue(entry.identity_matches(record, request))
        for key, value in (
            ("namespace_id", "ns_000000000102"),
            ("database_name", "other_database"),
            ("duty_key", "other_duty"),
            ("audience", "platform-admin"),
            ("tenant_key", "other-tenant"),
        ):
            changed = dict(record, **{key: value})
            with self.subTest(key=key):
                self.assertFalse(entry.identity_matches(changed, request))

    def test_bind_tenant_key_requires_a_legacy_tenant_identity(self):
        request = entry.resolve_request(environ(**{
            entry.OPERATION_ENV: "bind_tenant_key",
        }))
        record = {
            "namespace_id": request["namespace_id"],
            "database_name": request["database"],
            "duty_key": request["duty_key"],
            "audience": request["audience"],
            "tenant_key": "",
            "alias_ids": [{
                "alias": request["alias"],
                "alias_kind": "path",
                "is_primary": True,
                "retired_at": False,
            }],
        }
        self.assertTrue(entry.legacy_tenant_identity_matches(record, request))
        self.assertFalse(entry.identity_matches(record, request))
        self.assertFalse(entry.legacy_tenant_identity_matches(
            dict(record, tenant_key=request["tenant_key"]),
            request,
        ))
        self.assertFalse(entry.legacy_tenant_identity_matches(
            dict(record, tenant_key="another-tenant"),
            request,
        ))
        platform = entry.resolve_request(environ(
            **{entry.OPERATION_ENV: "bind_tenant_key"},
            **{
                entry.AUDIENCE_ENV: "platform-admin",
                entry.TENANT_KEY_ENV: "",
            },
        ))
        self.assertFalse(entry.legacy_tenant_identity_matches(record, platform))


if __name__ == "__main__":
    unittest.main()
