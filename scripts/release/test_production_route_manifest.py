#!/usr/bin/env python3
from __future__ import annotations

import copy
import json
import tempfile
import unittest
from pathlib import Path

from scripts.release import production_route_manifest as routes


ROOT = Path(__file__).resolve().parents[2]


def manifest() -> dict:
    return {
        "schema_version": routes.SCHEMA_VERSION,
        "environment_id": "prod",
        "route_version": "prod-routes-20261130-01",
        "entries": [
            {
                "kind": "platform_control",
                "namespace_id": "ns_000000000001",
                "alias": "platform",
                "path_prefix": "/platform-admin",
                "audience": "platform-admin",
                "upstream": "platform-edge:80",
            },
            {
                "kind": "tenant",
                "tenant_id": "ten_acme",
                "namespace_id": "ns_000000000002",
                "alias": "acme",
                "path_prefix": "/t/acme",
                "audience": "tenant",
                "upstream": "tenant-edge-acme:80",
            },
            {
                "kind": "tenant",
                "tenant_id": "ten_beta",
                "namespace_id": "ns_000000000003",
                "alias": "beta",
                "path_prefix": "/t/beta",
                "audience": "tenant",
                "upstream": "tenant-edge-beta:80",
            },
        ],
        "client_database_hint": {
            "headers": [
                "X-Odoo-Database",
                "X-Odoo-DB",
                "X-DB",
                "X-Odoo-DB-Locked",
            ],
            "query": "db",
            "action": "reject",
            "status": 409,
        },
        "unknown_namespace": {"status": 404, "code": "NS_UNKNOWN_NAMESPACE"},
        "missing_namespace": {"status": 400, "code": "NS_NAMESPACE_REQUIRED"},
    }


class ProductionRouteManifestTests(unittest.TestCase):
    def test_valid_manifest_renders_every_upstream(self) -> None:
        rendered = routes.render_nginx_maps(manifest())
        for alias, upstream in (
            ("platform", "platform-edge:80"),
            ("acme", "tenant-edge-acme:80"),
            ("beta", "tenant-edge-beta:80"),
        ):
            self.assertIn(f'"{alias}" "{upstream}";', rendered)
        self.assertIn("route_checksum=", rendered)
        self.assertNotIn("sc_demo", rendered)
        self.assertNotIn("sc_tenant_", rendered)

    def test_checksum_is_deterministic_across_entry_order(self) -> None:
        left = manifest()
        right = copy.deepcopy(left)
        right["entries"].reverse()
        self.assertEqual(routes.checksum(left), routes.checksum(right))

    def test_physical_database_identity_is_rejected(self) -> None:
        for key in ("database_name", "db_name", "odoo_db", "target_db"):
            payload = manifest()
            payload["entries"][1][key] = "sc_tenant_acme_prod"
            with self.subTest(key=key), self.assertRaisesRegex(
                routes.RouteManifestError,
                "database identity is forbidden",
            ):
                routes.validate_manifest(payload)

    def test_duplicate_alias_namespace_tenant_and_upstream_are_rejected(self) -> None:
        cases = (
            ("alias", ("acme", "/t/acme", "tenant-edge-other:80")),
            ("namespace_id", ("beta", "/t/beta", "tenant-edge-other:80")),
            ("tenant_id", ("beta", "/t/beta", "tenant-edge-other:80")),
            ("upstream", ("beta", "/t/beta", "tenant-edge-acme:80")),
        )
        for field, values in cases:
            payload = manifest()
            row = payload["entries"][2]
            row[field], row["path_prefix"], row["upstream"] = values
            with self.subTest(field=field), self.assertRaises(routes.RouteManifestError):
                routes.validate_manifest(payload)

    def test_platform_route_is_exact_and_required(self) -> None:
        payload = manifest()
        payload["entries"] = [row for row in payload["entries"] if row["kind"] == "tenant"]
        with self.assertRaisesRegex(routes.RouteManifestError, "platform_control"):
            routes.validate_manifest(payload)
        payload = manifest()
        payload["entries"][0]["audience"] = "tenant"
        with self.assertRaises(routes.RouteManifestError):
            routes.validate_manifest(payload)

    def test_tenant_path_must_match_alias(self) -> None:
        payload = manifest()
        payload["entries"][1]["path_prefix"] = "/t/beta"
        with self.assertRaisesRegex(routes.RouteManifestError, "audience/prefix"):
            routes.validate_manifest(payload)

    def test_unsafe_upstream_is_rejected(self) -> None:
        for upstream in (
            "https://tenant-edge-acme:80",
            "tenant-edge-acme",
            "tenant-edge-acme:80/path",
            "tenant-edge-acme:99999",
        ):
            payload = manifest()
            payload["entries"][1]["upstream"] = upstream
            with self.subTest(upstream=upstream), self.assertRaises(routes.RouteManifestError):
                routes.validate_manifest(payload)

    def test_client_database_hint_contract_is_exact(self) -> None:
        payload = manifest()
        payload["client_database_hint"]["status"] = 200
        with self.assertRaisesRegex(routes.RouteManifestError, "database hint"):
            routes.validate_manifest(payload)

    def test_unknown_and_missing_namespace_contracts_are_exact(self) -> None:
        for key, value in (
            ("unknown_namespace", {"status": 400, "code": "NS_UNKNOWN_NAMESPACE"}),
            ("missing_namespace", {"status": 404, "code": "NS_NAMESPACE_REQUIRED"}),
        ):
            payload = manifest()
            payload[key] = value
            with self.subTest(key=key), self.assertRaises(routes.RouteManifestError):
                routes.validate_manifest(payload)

    def test_render_outputs_are_deterministic(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            result = routes.render_outputs(manifest(), Path(temp))
            map_text = Path(result["map_path"]).read_text()
            identity = json.loads(Path(result["identity_path"]).read_text())
            self.assertEqual(routes.render_nginx_maps(manifest()), map_text)
            self.assertEqual(identity["route_checksum"], result["route_checksum"])
            self.assertEqual(identity["tenant_count"], 2)

    def test_gateway_template_consumes_generated_maps_without_a_default_tenant(self) -> None:
        template = (
            ROOT / "config/nginx/templates/production-gateway.conf.template"
        ).read_text()
        self.assertIn("include /etc/nginx/sc-routes/routes.map.conf;", template)
        self.assertIn("proxy_pass http://$sc_proxy_upstream;", template)
        self.assertNotIn("SC_PROXY_DEFAULT_UPSTREAM", template)
        self.assertIn('NS_UNKNOWN_NAMESPACE', template)
        self.assertIn('NS_NAMESPACE_REQUIRED', template)

    def test_gateway_entrypoint_requires_explicit_route_identity(self) -> None:
        script = (
            ROOT / "scripts/release/render_production_gateway_conf.sh"
        ).read_text()
        for marker in (
            "SC_ENTRY_SHARED_SECRET",
            "SC_ENTRY_ROUTE_VERSION",
            "SC_ROUTE_MAP_FILE",
            "nginx -t",
        ):
            self.assertIn(marker, script)


if __name__ == "__main__":
    unittest.main()
