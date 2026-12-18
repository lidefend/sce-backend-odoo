#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Mutation tests for the Batch C entry guard.

Each test removes or restores one mechanism the guard exists to protect, so a
future edit that quietly reintroduces a client database hint fails here first.
"""

import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MODULE_PATH = ROOT / "scripts/verify/nginx_proxy_db_authority_guard.py"
TEMPLATE = ROOT / "config/nginx/templates/default.conf.template"
COMPOSE = ROOT / "docker-compose.yml"
RENDERER = ROOT / "scripts/render_nginx_conf.sh"


def _load():
    spec = importlib.util.spec_from_file_location("nginx_proxy_db_authority_guard", MODULE_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class NginxProxyDbAuthorityGuardTest(unittest.TestCase):
    def setUp(self):
        self.guard = _load()
        self.template = TEMPLATE.read_text(encoding="utf-8")
        self.compose = COMPOSE.read_text(encoding="utf-8")
        self.renderer = RENDERER.read_text(encoding="utf-8")
        self.local_route_map = self.guard.LOCAL_ROUTE_MAP.read_text(encoding="utf-8")

    def probe(self, **overrides):
        return self.guard.probe(
            template=overrides.get("template", self.template),
            compose=overrides.get("compose", self.compose),
            renderer=overrides.get("renderer", self.renderer),
            local_route_map=overrides.get("local_route_map", self.local_route_map),
            legacy_conf_exists=False,
            route_maps=overrides.get("route_maps"),
            duty_stack=overrides.get("duty_stack"),
        )

    def test_shipped_entry_is_clean(self):
        self.assertEqual([], self.probe())

    def test_restoring_a_header_database_map_is_refused(self):
        mutated = self.template.replace(
            "map $uri $sc_path_ns {",
            "map $http_x_odoo_db $sc_legacy_header_db {\n  default $http_x_odoo_db;\n}\n\nmap $uri $sc_path_ns {",
            1,
        )
        errors = self.probe(template=mutated)
        self.assertTrue(any("$http_x_odoo_db" in item for item in errors), errors)

    def test_restoring_a_query_database_map_is_refused(self):
        mutated = self.template.replace(
            "map $uri $sc_path_ns {",
            "map $arg_db $sc_legacy_query_db {\n  default $arg_db;\n}\n\nmap $uri $sc_path_ns {",
            1,
        )
        errors = self.probe(template=mutated)
        self.assertTrue(any("$arg_db" in item for item in errors), errors)

    def test_dropping_the_namespace_stamp_is_refused(self):
        mutated = self.template.replace("    proxy_set_header X-SC-Namespace    $sc_path_ns;\n", "")
        errors = self.probe(template=mutated)
        self.assertTrue(any("X-SC-Namespace" in item for item in errors), errors)

    def test_dropping_the_declared_alias_whitelist_is_refused(self):
        rendered, _ = self.guard._read_route_maps()
        duty = next(iter(rendered))
        rendered[duty] = rendered[duty].replace(
            "map $sc_path_ns $sc_declared_ns {", "map $sc_path_ns $sc_undeclared_probe {", 1,
        )
        errors = self.probe(route_maps=rendered)
        self.assertTrue(any("declared-alias whitelist" in item for item in errors), errors)

    def test_dropping_the_generated_map_include_or_mount_is_refused(self):
        template = self.template.replace(self.guard.ROUTE_MAP_INCLUDE, f"# {self.guard.ROUTE_MAP_INCLUDE}", 1)
        self.assertTrue(any("must be included" in item for item in self.probe(template=template)))
        stack = self.guard.DUTY_STACK.read_text(encoding="utf-8")
        mount = f"      - {self.guard.ROUTE_MAP_MOUNT}"
        for replacement in ("", f"      # - {self.guard.ROUTE_MAP_MOUNT}"):
            with self.subTest(replacement=replacement):
                mutated = stack.replace(mount, replacement, 1)
                self.assertNotEqual(stack, mutated)
                self.assertTrue(any(self.guard.ROUTE_MAP_MOUNT in item for item in self.probe(duty_stack=mutated)))

    def test_dropping_the_local_route_map_mount_is_refused(self):
        mount = f"      - {self.guard.LOCAL_ROUTE_MAP_MOUNT}\n"
        self.assertEqual(self.compose.count(mount), 1)
        mutated = self.compose.replace(mount, "", 1)
        errors = self.probe(compose=mutated)
        self.assertTrue(any(self.guard.LOCAL_ROUTE_MAP_MOUNT in item for item in errors), errors)

    def test_local_route_map_keeps_the_clean_alias(self):
        mutated = self.local_route_map.replace('  "clean" "clean";\n', "", 1)
        self.assertNotEqual(mutated, self.local_route_map)
        errors = self.probe(local_route_map=mutated)
        self.assertTrue(any("declared-alias whitelist differs" in item for item in errors), errors)

    def test_nginx_owns_the_route_mount_and_cookie_environment(self):
        source = self.guard.DUTY_STACK.read_text(encoding="utf-8")
        for declaration, section, diagnostic in (
            (f"- {self.guard.ROUTE_MAP_MOUNT}", "volumes", self.guard.ROUTE_MAP_MOUNT),
            ("SC_ENTRY_COOKIE_SCOPE: ${SC_ENTRY_COOKIE_SCOPE}", "environment", "SC_ENTRY_COOKIE_SCOPE"),
        ):
            with self.subTest(declaration=declaration):
                line = f"      {declaration}\n"
                self.assertEqual(source.count(line), 1)
                db_section = f"    {section}:\n"
                moved = source.replace(line, "", 1).replace(db_section, db_section + line, 1)
                errors = self.probe(duty_stack=moved)
                self.assertTrue(any(diagnostic in error for error in errors), errors)

    def test_an_inline_comment_does_not_supply_the_route_include(self):
        template = self.template.replace(self.guard.ROUTE_MAP_INCLUDE, "", 1)
        template = template.replace("default upgrade;", f"default upgrade; # {self.guard.ROUTE_MAP_INCLUDE}", 1)
        self.assertTrue(any("must be included" in error for error in self.probe(template=template)))

    def test_generated_upstream_must_match_route_declaration(self):
        rendered, expected = self.guard._read_route_maps()
        duty = next(name for name, aliases in expected.items() if aliases)
        alias, (upstream, _) = next(iter(expected[duty].items()))
        rendered[duty] = rendered[duty].replace(f'"{alias}" "{upstream}";', f'"{alias}" "wrong-route:80";', 1)
        self.assertTrue(any("namespace upstream differs" in item for item in self.probe(route_maps=rendered)))

    def test_template_does_not_override_the_generated_route_map(self):
        mutated = self.template + '\nmap   $sc_path_ns $sc_proxy_upstream { default ""; }\n'
        self.assertTrue(any("without local overrides" in item for item in self.probe(template=mutated)))

    def test_an_empty_local_alias_default_is_refused(self):
        mutated = self.compose.replace(
            "${SC_DECLARED_NAMESPACE_ALIASES:-demo}",
            "${SC_DECLARED_NAMESPACE_ALIASES:-}",
            1,
        )
        errors = self.probe(compose=mutated)
        self.assertTrue(
            any("SC_DECLARED_NAMESPACE_ALIASES" in item for item in errors), errors
        )

    def test_dropping_the_missing_namespace_refusal_is_refused(self):
        mutated = self.template.replace(
            '      return 400 \'{"error":"NS_NAMESPACE_REQUIRED"}\';\n', ""
        )
        errors = self.probe(template=mutated)
        self.assertTrue(any("NS_NAMESPACE_REQUIRED" in item for item in errors), errors)

    def test_dropping_the_root_api_refusal_is_refused(self):
        mutated = self.template.replace("  location /api/ {", "  location /api-disabled/ {", 1)
        errors = self.probe(template=mutated)
        self.assertTrue(
            any("namespace-less" in item and "NS_NAMESPACE_REQUIRED" in item for item in errors),
            errors,
        )

    def test_dropping_the_relative_root_redirect_is_refused(self):
        mutated = self.template.replace("  absolute_redirect off;\n", "", 1)
        errors = self.probe(template=mutated)
        self.assertTrue(any("absolute_redirect off" in item for item in errors), errors)

    def test_dropping_the_json_default_type_is_refused(self):
        mutated = self.template.replace("  default_type application/json;\n", "", 1)
        errors = self.probe(template=mutated)
        self.assertTrue(any("application/json" in item for item in errors), errors)

    def test_dropping_the_illegal_prefix_refusal_is_refused(self):
        mutated = self.template.replace(
            '      return 404 \'{"error":"NS_UNKNOWN_NAMESPACE"}\';\n', ""
        )
        errors = self.probe(template=mutated)
        self.assertTrue(any("NS_UNKNOWN_NAMESPACE" in item for item in errors), errors)

    def test_dropping_the_tenant_fallback_location_is_refused(self):
        mutated = self.template.replace("  location ~ ^/t/ {", "  location ~ ^/t-disabled/ {", 1)
        errors = self.probe(template=mutated)
        self.assertTrue(any("NS_UNKNOWN_NAMESPACE" in item for item in errors), errors)

    def test_dropping_the_shared_secret_injection_is_refused(self):
        mutated = self.compose.replace("SC_ENTRY_SHARED_SECRET:", "SC_ENTRY_SHARED_SECRET_RETIRED:")
        errors = self.probe(compose=mutated)
        self.assertTrue(any("SC_ENTRY_SHARED_SECRET" in item for item in errors), errors)

    def test_reintroducing_a_database_default_is_refused(self):
        mutated = self.compose.replace(
            "SC_PROXY_DEFAULT_UPSTREAM:", "SC_PROXY_DEFAULT_DB: ${DB_NAME}\n      SC_PROXY_DEFAULT_UPSTREAM:", 1
        )
        errors = self.probe(compose=mutated)
        self.assertTrue(any("database-name injection" in item for item in errors), errors)

    def test_publishing_a_database_in_runtime_config_is_refused(self):
        mutated = self.renderer.replace('"entryContract":"v2"', '"odooDb":"sc_demo","entryContract":"v2"', 1)
        errors = self.probe(renderer=mutated)
        self.assertTrue(any("must not publish a database name" in item for item in errors), errors)

    def test_double_cookie_path_rewrite_is_refused(self):
        mutated = self.template.replace(
            "proxy_cookie_path / $sc_proxy_cookie_path;",
            "proxy_cookie_path / $sc_entry_cookie_path;",
            1,
        )
        errors = self.probe(template=mutated)
        self.assertTrue(any("double the namespace prefix" in item for item in errors), errors)

    def test_dropping_the_platform_aware_cookie_map_is_refused(self):
        mutated = self.template.replace(
            "map $sc_entry_cookie_scope $sc_proxy_cookie_path {",
            "map $sc_entry_cookie_scope $sc_unused_cookie_path {",
            1,
        )
        errors = self.probe(template=mutated)
        self.assertTrue(any("session cookie path" in item for item in errors), errors)

    def test_private_cookie_scope_must_leave_upstream_path_unchanged(self):
        mutated = self.template.replace('  "1"      /;', '  "1"      $sc_entry_cookie_path;', 1)
        errors = self.probe(template=mutated)
        self.assertTrue(any("declared serving/private cookie scope" in item for item in errors), errors)

    def test_each_database_hint_requires_its_own_conflict_refusal(self):
        for hint in ("header", "query"):
            with self.subTest(hint=hint):
                block = f"  if ($sc_client_db_{hint}_present) {{\n    {self.guard.HINT_REFUSAL}\n  }}"
                mutated = self.template.replace(block, "", 1)
                self.assertNotEqual(self.template, mutated)
                errors = self.probe(template=mutated)
                self.assertTrue(any(hint in item and "NS_DATABASE_HINT_CONFLICT" in item for item in errors), errors)

    def test_hint_refusal_must_belong_to_the_serving_server(self):
        hint = "query"
        block = f"  if ($sc_client_db_{hint}_present) {{\n    {self.guard.HINT_REFUSAL}\n  }}"
        self.assertIn(block, self.template)
        template = self.template.replace(block, "", 1)
        moved = template + f"\nserver {{\n  listen 8088;\n{block}\n}}\n"
        errors = self.probe(template=moved)
        self.assertTrue(any(hint in item and "NS_DATABASE_HINT_CONFLICT" in item for item in errors), errors)

    def test_each_database_hint_map_reports_present_for_nonempty_input(self):
        for hint, empty in (("header", '":::"'), ("query", '""')):
            with self.subTest(hint=hint):
                name = f"$sc_client_db_{hint}_present"
                current = f" {name} {{\n  default 1;\n  {empty}"
                mutated = self.template.replace(current, current.replace("default 1;", "default 0;"), 1)
                self.assertNotEqual(self.template, mutated)
                errors = self.probe(template=mutated)
                self.assertTrue(any(hint in item and "detection map" in item for item in errors), errors)

    def test_silently_ignoring_the_x_odoo_database_hint_is_refused(self):
        mutated = self.template.replace("$http_x_odoo_database:", "$http_odoo_database:", 1)
        errors = self.probe(template=mutated)
        self.assertTrue(any("X-Odoo-Database" in item for item in errors), errors)


if __name__ == "__main__":
    unittest.main()
