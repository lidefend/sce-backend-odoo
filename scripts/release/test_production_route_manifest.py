#!/usr/bin/env python3
from __future__ import annotations

import copy
import json
import tempfile
import unittest
from pathlib import Path

from scripts.release import production_route_manifest as routes


ROOT = Path(__file__).resolve().parents[2]
PRODUCTION_GATEWAY_TEMPLATE = ROOT / "config/nginx/production-gateway.conf.template"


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


def namespace_projection() -> dict:
    return {
        "schema_version": routes.NAMESPACE_SCHEMA_VERSION,
        "environment_id": "prod",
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
                "alias": "acme",
                "alias_kind": "path",
                "audience": "tenant",
                "lifecycle_state": "active",
                "duty_key": "tenant_acme",
                "tenant_key": "ten_acme",
            },
            {
                "namespace_id": "ns_000000000003",
                "alias": "retired",
                "alias_kind": "path",
                "audience": "tenant",
                "lifecycle_state": "retired",
                "duty_key": "tenant_retired",
                "tenant_key": "ten_retired",
            },
        ],
    }


def upstream_bindings() -> dict:
    return {
        "schema_version": routes.BINDING_SCHEMA_VERSION,
        "environment_id": "prod",
        "bindings": [
            {
                "duty_key": "platform_control",
                "upstream": "platform-edge:80",
                "tenant_id": "",
            },
            {
                "duty_key": "tenant_acme",
                "upstream": "tenant-edge-acme:80",
                "tenant_id": "ten_acme",
            },
        ],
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
            ("alias", {"alias": "acme", "path_prefix": "/t/acme"}),
            ("namespace_id", {"namespace_id": "ns_000000000002"}),
            ("tenant_id", {"tenant_id": "ten_acme"}),
            ("upstream", {"upstream": "tenant-edge-acme:80"}),
        )
        for field, changes in cases:
            payload = manifest()
            row = payload["entries"][2]
            row.update(changes)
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

    def test_platform_only_is_valid_for_daily_management_but_not_production(self) -> None:
        payload = manifest()
        payload["entries"] = [row for row in payload["entries"] if row["kind"] == "platform_control"]
        with self.assertRaisesRegex(routes.RouteManifestError, "one tenant route"):
            routes.validate_manifest(payload)
        payload["environment_id"] = "daily"
        self.assertEqual(routes.validate_manifest(payload), payload)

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
        template = PRODUCTION_GATEWAY_TEMPLATE.read_text()
        self.assertIn("include /etc/nginx/sc-routes/routes.map.conf;", template)
        self.assertIn("proxy_pass http://$sc_proxy_upstream;", template)
        self.assertNotIn("SC_PROXY_DEFAULT_UPSTREAM", template)
        self.assertIn('NS_UNKNOWN_NAMESPACE', template)
        self.assertIn('NS_NAMESPACE_REQUIRED', template)

    def test_production_gateway_template_is_outside_auto_render_directory(self) -> None:
        auto_templates = ROOT / "config/nginx/templates"
        self.assertFalse(PRODUCTION_GATEWAY_TEMPLATE.is_relative_to(auto_templates))
        self.assertEqual(
            {path.name for path in auto_templates.iterdir() if path.is_file()},
            {"default.conf.template"},
        )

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

    def test_namespace_projection_and_bindings_compose(self) -> None:
        composed = routes.compose_manifest(
            namespace_projection(),
            upstream_bindings(),
            environment_id="prod",
            route_version="prod-routes-20261130-02",
        )
        self.assertEqual(len(composed["entries"]), 2)
        self.assertEqual(
            {item["alias"] for item in composed["entries"]},
            {"platform", "acme"},
        )
        self.assertNotIn("retired", routes.render_nginx_maps(composed))
        self.assertIn('"acme" "tenant-edge-acme:80";', routes.render_nginx_maps(composed))

    def test_existing_platform_tenant_keys_are_valid_route_identities(self) -> None:
        projection = namespace_projection()
        bindings = upstream_bindings()
        projection["namespaces"][1]["tenant_key"] = "sc-demo-main"
        bindings["bindings"][1]["tenant_id"] = "sc-demo-main"
        composed = routes.compose_manifest(
            projection,
            bindings,
            environment_id="prod",
            route_version="prod-routes-20261204-01",
        )
        self.assertIn('"acme" "tenant-edge-acme:80";', routes.render_nginx_maps(composed))

    def test_bindings_must_exactly_cover_active_namespaces(self) -> None:
        for mutate in (
            lambda payload: payload["bindings"].pop(),
            lambda payload: payload["bindings"].append({
                "duty_key": "tenant_extra",
                "upstream": "tenant-edge-extra:80",
                "tenant_id": "ten_extra",
            }),
        ):
            bindings = upstream_bindings()
            mutate(bindings)
            with self.assertRaisesRegex(routes.RouteManifestError, "exactly cover"):
                routes.compose_manifest(
                    namespace_projection(),
                    bindings,
                    environment_id="prod",
                    route_version="prod-routes-20261130-02",
                )

    def test_environment_must_agree_across_projection_bindings_and_request(self) -> None:
        for object_name in ("namespaces", "bindings"):
            projection = namespace_projection()
            bindings = upstream_bindings()
            if object_name == "namespaces":
                projection["environment_id"] = "uat"
            else:
                bindings["environment_id"] = "uat"
            with self.subTest(object_name=object_name), self.assertRaisesRegex(
                routes.RouteManifestError,
                "environment mismatch",
            ):
                routes.compose_manifest(
                    projection,
                    bindings,
                    environment_id="prod",
                    route_version="prod-routes-20261130-02",
                )

    def test_duplicate_duty_and_upstream_bindings_are_rejected(self) -> None:
        for field, value in (("duty_key", "tenant_acme"), ("upstream", "tenant-edge-acme:80")):
            bindings = upstream_bindings()
            bindings["bindings"].append({
                "duty_key": "tenant_other",
                "upstream": "tenant-edge-other:80",
                "tenant_id": "ten_other",
            })
            bindings["bindings"][-1][field] = value
            with self.subTest(field=field), self.assertRaises(routes.RouteManifestError):
                routes.compose_manifest(
                    namespace_projection(),
                    bindings,
                    environment_id="prod",
                    route_version="prod-routes-20261130-02",
                )

    def test_tenant_binding_requires_tenant_id(self) -> None:
        bindings = upstream_bindings()
        bindings["bindings"][1]["tenant_id"] = ""
        with self.assertRaisesRegex(routes.RouteManifestError, "tenant_id"):
            routes.compose_manifest(
                namespace_projection(),
                bindings,
                environment_id="prod",
                route_version="prod-routes-20261130-02",
            )

    def test_active_tenant_identity_must_match_projection(self) -> None:
        projection = namespace_projection()
        projection["namespaces"][1]["tenant_key"] = "ten_other"
        with self.assertRaisesRegex(routes.RouteManifestError, "tenant identity mismatch"):
            routes.compose_manifest(
                projection,
                upstream_bindings(),
                environment_id="prod",
                route_version="prod-routes-20261130-02",
            )

    def test_active_tenant_requires_projection_tenant_key(self) -> None:
        projection = namespace_projection()
        projection["namespaces"][1]["tenant_key"] = ""
        with self.assertRaisesRegex(routes.RouteManifestError, "requires tenant_key"):
            routes.compose_manifest(
                projection,
                upstream_bindings(),
                environment_id="prod",
                route_version="prod-routes-20261130-02",
            )

    def test_platform_binding_cannot_carry_tenant_id(self) -> None:
        bindings = upstream_bindings()
        bindings["bindings"][0]["tenant_id"] = "ten_platform"
        with self.assertRaisesRegex(routes.RouteManifestError, "cannot carry tenant_id"):
            routes.compose_manifest(
                namespace_projection(),
                bindings,
                environment_id="prod",
                route_version="prod-routes-20261130-02",
            )

    def test_platform_namespace_cannot_carry_tenant_key(self) -> None:
        projection = namespace_projection()
        projection["namespaces"][0]["tenant_key"] = "ten_platform"
        with self.assertRaisesRegex(routes.RouteManifestError, "cannot carry tenant_key"):
            routes.compose_manifest(
                projection,
                upstream_bindings(),
                environment_id="prod",
                route_version="prod-routes-20261130-02",
            )

    def test_database_identity_is_rejected_from_projection_and_bindings(self) -> None:
        for document_name in ("projection", "bindings"):
            projection = namespace_projection()
            bindings = upstream_bindings()
            target = projection["namespaces"][1] if document_name == "projection" else bindings["bindings"][1]
            target["database_name"] = "sc_tenant_acme_prod"
            with self.subTest(document_name=document_name), self.assertRaisesRegex(
                routes.RouteManifestError,
                "database identity is forbidden",
            ):
                routes.compose_manifest(
                    projection,
                    bindings,
                    environment_id="prod",
                    route_version="prod-routes-20261130-02",
                )


if __name__ == "__main__":
    unittest.main()
