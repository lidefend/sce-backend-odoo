#!/usr/bin/env python3
from __future__ import annotations

import copy
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from scripts.ops import daily_runtime_namespace_route_entry as entry_builder


ROOT = Path(__file__).resolve().parents[2]


def declaration() -> dict:
    payload = json.loads(
        (ROOT / "config/ops/daily_runtime_database_duties.v1.json").read_text()
    )
    payload["duties"].append({
        "duty": "customer_tenant_alpha",
        "database": "sc_tenant_alpha_dev",
        "database_role": "sc_tenant_alpha_dev_app",
        "dbfilter": "^sc_tenant_alpha_dev$",
        "environment_id": "daily-dev-alpha",
        "tenant_key": "alpha",
        "data_purpose": "customer",
        "cluster": {
            "compose_project": "sc-tenant-alpha-dev",
            "container": "sc-tenant-alpha-dev-db-1",
            "data_volume": "sc_tenant_alpha_dev_db_data",
            "maintenance_role": "sc_tenant_alpha_dev_maintenance",
            "system_identifier": "1",
        },
        "custody": {
            "database_present": True,
            "database_role_present": True,
            "role_compliance": "compliant",
            "service_face": "initialized",
        },
        "storage": {
            "compose_project": "sc-tenant-alpha-dev",
            "odoo_data_volume": "sc_tenant_alpha_dev_odoo_data",
            "redis_data_volume": "sc_tenant_alpha_dev_redis_data",
            "filestore_scope": "sc_tenant_alpha_dev",
            "session_namespace": "sc_tenant_alpha_dev",
            "backup_namespace": "backups/alpha",
        },
        "routing": {
            "list_db": False,
            "nginx_bind_host": "127.0.0.1",
            "nginx_host_port": 18099,
            "odoo_bind_host": "127.0.0.1",
            "odoo_loopback_port": 18098,
        },
        "section_11": {
            "CUSTOMER_BUSINESS_DATA_ALLOWED": True,
            "EXACT_DATABASE_FILTER_CONFIRMED": True,
            "FILESTORE_IDENTITY_CONFIRMED": True,
            "FIXTURE_ALLOWED": False,
            "IS_CUSTOMER_TENANT_DATABASE": True,
            "IS_INDUSTRY_CATALOG_DATABASE": False,
            "IS_ISOLATED_REHEARSAL_DATABASE": False,
            "IS_PLATFORM_CONTROL_DATABASE": False,
            "TARGET_DATABASE_ROLE": "customer_tenant",
            "TARGET_ENVIRONMENT_ID": "daily-dev-alpha",
            "TARGET_TENANT_ID": "alpha",
        },
        "stack": copy.deepcopy(payload["duties"][1]["stack"]),
    })
    return payload


def projection() -> dict:
    return {
        "schema_version": entry_builder.PROJECTION_SCHEMA,
        "environment_id": "daily-dev",
        "namespaces": [
            {
                "namespace_id": "ns_000000000001",
                "alias": "platform",
                "alias_kind": "path",
                "audience": "platform-admin",
                "lifecycle_state": "active",
                "duty_key": "platform_control",
                "tenant_key": "",
            },
            {
                "namespace_id": "ns_000000000002",
                "alias": "demo",
                "alias_kind": "path",
                "audience": "tenant",
                "lifecycle_state": "active",
                "duty_key": "demo",
                "tenant_key": "sc-demo-main",
            },
            {
                "namespace_id": "ns_000000000003",
                "alias": "alpha",
                "alias_kind": "path",
                "audience": "tenant",
                "lifecycle_state": "active",
                "duty_key": "customer_tenant_alpha",
                "tenant_key": "alpha",
            },
            {
                "namespace_id": "ns_000000000004",
                "alias": "retired",
                "alias_kind": "path",
                "audience": "tenant",
                "lifecycle_state": "retired",
                "duty_key": "customer_tenant_retired",
                "tenant_key": "retired",
            },
        ],
    }


def base_entry() -> dict:
    return json.loads((ROOT / "config/ops/daily_runtime_entry.v1.json").read_text())


class DailyRuntimeNamespaceRouteEntryTests(unittest.TestCase):
    def test_active_projection_derives_public_routes_and_exact_upstreams(self):
        entry, facts = entry_builder.normalize_entry(
            base_entry(),
            declaration(),
            projection(),
            environment_id="daily-dev",
        )
        routes = {row["alias"]: row for row in facts["public_manifest"]["entries"]}
        self.assertEqual(set(routes), {"platform", "demo", "alpha"})
        self.assertEqual(routes["platform"]["upstream"], "sc-platform-control-dev-nginx-1:80")
        self.assertEqual(routes["demo"]["upstream"], "odoo:8069")
        self.assertEqual(
            routes["alpha"]["upstream"],
            "sc-tenant-alpha-dev-nginx-1:80",
        )
        runtime_routes = {row["duty"]: row for row in entry["routes"]}
        self.assertTrue(runtime_routes["demo"]["default"])
        self.assertFalse(runtime_routes["customer_tenant_alpha"]["default"])
        self.assertEqual(
            runtime_routes["customer_tenant_alpha"]["upstream"],
            "sc-tenant-alpha-dev-nginx-1:80",
        )
        rendered = entry_builder.route_manifest.render_nginx_maps(
            facts["public_manifest"]
        )
        self.assertNotIn("sc_tenant_alpha_dev", rendered)
        self.assertIn('"alpha" "sc-tenant-alpha-dev-nginx-1:80";', rendered)

    def test_inactive_namespace_is_not_routed(self):
        entry, _facts = entry_builder.normalize_entry(
            base_entry(),
            declaration(),
            projection(),
            environment_id="daily-dev",
        )
        self.assertNotIn(
            "customer_tenant_retired",
            {row["duty"] for row in entry["routes"]},
        )

    def test_missing_duty_and_tenant_key_mismatch_fail_closed(self):
        missing = projection()
        missing["namespaces"][2]["duty_key"] = "customer_tenant_missing"
        with self.assertRaisesRegex(entry_builder.RouteEntryError, "undeclared duty"):
            entry_builder.normalize_entry(
                base_entry(), declaration(), missing, environment_id="daily-dev"
            )
        mismatch = projection()
        mismatch["namespaces"][2]["tenant_key"] = "other"
        with self.assertRaisesRegex(entry_builder.RouteEntryError, "tenant key"):
            entry_builder.normalize_entry(
                base_entry(), declaration(), mismatch, environment_id="daily-dev"
            )

    def test_inactive_platform_namespace_fails_closed(self):
        payload = projection()
        payload["namespaces"][0]["lifecycle_state"] = "suspended"
        with self.assertRaisesRegex(entry_builder.RouteEntryError, "platform namespace"):
            entry_builder.normalize_entry(base_entry(), declaration(), payload, environment_id="daily-dev")

    def test_demo_pause_keeps_platform_and_other_active_tenants_routable(self):
        from scripts.ops import daily_runtime_database_duty as runtime

        payload = projection()
        demo = payload["namespaces"][1]
        demo["lifecycle_state"] = "suspended"
        for other_state in ("active", "suspended"):
            with self.subTest(other_state=other_state):
                payload["namespaces"][2]["lifecycle_state"] = other_state
                entry, receipt = entry_builder.normalize_entry(
                    base_entry(), declaration(), payload, environment_id="daily-dev",
                )
                self.assertEqual(runtime.validate_entry(entry, declaration()), [])
                expected = ["alpha", "platform"] if other_state == "active" else ["platform"]
                self.assertEqual(runtime.runtime_route_maps(entry, declaration())["public_aliases"], expected)
                self.assertEqual({row["alias"] for row in receipt["public_manifest"]["entries"]}, set(expected))
                self.assertEqual(entry["public_entry"]["root_path_redirect_location"], "/platform-admin/")
        demo["lifecycle_state"] = "active"
        entry, _ = entry_builder.normalize_entry(base_entry(), declaration(), payload, environment_id="daily-dev")
        self.assertEqual(runtime.runtime_route_maps(entry, declaration())["public_aliases"], ["demo", "platform"])
        self.assertEqual(entry["public_entry"]["root_path_redirect_location"], "/t/demo/")

    def test_duplicate_active_alias_is_rejected_by_the_shared_composer(self):
        payload = projection()
        payload["namespaces"][2]["alias"] = "demo"
        with self.assertRaisesRegex(
            entry_builder.route_manifest.RouteManifestError,
            "duplicate",
        ):
            entry_builder.normalize_entry(
                base_entry(), declaration(), payload, environment_id="daily-dev"
            )

    def test_projection_script_requires_all_producer_fields(self):
        payload = projection()
        del payload["namespaces"][0]["tenant_key"]
        with self.assertRaisesRegex(entry_builder.RouteEntryError, "row 0"):
            entry_builder.validate_projection(payload, "daily-dev")

    def test_digest_is_deterministic(self):
        self.assertEqual(
            entry_builder._digest({"b": 2, "a": 1}),
            entry_builder._digest({"a": 1, "b": 2}),
        )

    def test_the_real_file_can_be_executed_as_a_script(self):
        environment = os.environ.copy()
        environment.pop("PYTHONPATH", None)
        process = subprocess.run(
            [
                sys.executable,
                str(ROOT / "scripts/ops/daily_runtime_namespace_route_entry.py"),
                "--help",
            ],
            cwd=ROOT,
            env=environment,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
        )
        self.assertEqual(process.returncode, 0, process.stderr)
        self.assertIn("usage:", process.stdout)

    def test_projection_uses_the_odoo_container_not_the_database_container(self):
        platform = {
            "database": "sc_platform_control",
            "cluster": {
                "container": "sc-platform-control-dev-db-1",
                "compose_project": "sc-platform-control-dev",
            },
        }
        container, database, command = entry_builder.projection_command(platform)
        self.assertEqual(container, "sc-platform-control-dev-odoo-1")
        self.assertEqual(database, "sc_platform_control")
        self.assertIn("docker exec -i sc-platform-control-dev-odoo-1 odoo shell", command)
        self.assertNotIn("sc-platform-control-dev-db-1", command)


if __name__ == "__main__":
    unittest.main()
