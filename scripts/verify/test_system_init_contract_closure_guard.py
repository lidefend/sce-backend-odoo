from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from scripts.verify import system_init_contract_closure_guard as guard


class SystemInitContractClosureGuardTest(unittest.TestCase):
    def test_current_repository_closes_the_final_backlog_boundaries(self) -> None:
        self.assertEqual(guard.closure_errors(), [])

    def test_usage_matrix_distinguishes_route_authority_and_entry_source(self) -> None:
        source = (
            guard.ROOT / guard.USAGE_MATRIX_PATH
        ).read_text(encoding="utf-8")
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            matrix = root / guard.USAGE_MATRIX_PATH
            matrix.parent.mkdir(parents=True)
            matrix.write_text(
                source.replace(
                    "keep; must equal delivery_engine.route_authority and mismatch blocks startup",
                    "diagnostic; no direct web decision",
                ),
                encoding="utf-8",
            )
            errors = guard.usage_matrix_errors(root)
        self.assertTrue(
            any("route_authority.source must document" in error for error in errors),
            errors,
        )
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            matrix = root / guard.USAGE_MATRIX_PATH
            matrix.parent.mkdir(parents=True)
            matrix.write_text(
                source.replace(
                    "keep while canonical navigation uses entry-level source consistency comparison",
                    "keep while canonical carrier uses it",
                ),
                encoding="utf-8",
            )
            errors = guard.usage_matrix_errors(root)
        self.assertTrue(
            any("entry.source must document" in error for error in errors),
            errors,
        )

    def test_route_authority_and_entry_source_are_separate_facts(self) -> None:
        self.assertIn("route_authority.source", guard.CRITICAL_FIELDS)
        self.assertIn("entry.source", guard.CRITICAL_FIELDS)
        self.assertNotIn("source", guard.CRITICAL_FIELDS)

    def test_comment_only_consumer_evidence_is_rejected(self) -> None:
        matrix = {
            "buckets": list(guard.BUCKETS),
            "fields": [
                {
                    "field": field,
                    "boundary": "backend_or_diagnostic",
                    "consumers": [],
                    "retain_reason": "test disposition",
                }
                for field in guard.CRITICAL_FIELDS
            ],
        }
        for row in matrix["fields"]:
            if row["field"] == "domain":
                row.update({
                    "boundary": "page_level_transitional",
                    "consumers": [{
                        "path": "frontend/apps/web/src/router/index.ts",
                        "token": "domain: entry.domain",
                    }],
                    "removal_gate": "entry protocol",
                })
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "frontend/apps/web/src/router/index.ts"
            source.parent.mkdir(parents=True)
            source.write_text("// domain: entry.domain\n", encoding="utf-8")
            errors = guard.consumer_evidence_errors(root, matrix)
        self.assertTrue(any("consumer token is missing" in error for error in errors))

    def test_transitional_field_requires_a_removal_gate(self) -> None:
        matrix = {
            "buckets": list(guard.BUCKETS),
            "fields": [
                {
                    "field": field,
                    "boundary": "backend_or_diagnostic",
                    "consumers": [],
                    "retain_reason": "test disposition",
                }
                for field in guard.CRITICAL_FIELDS
            ],
        }
        for row in matrix["fields"]:
            if row["field"] == "model":
                row.update({
                    "boundary": "page_level_transitional",
                    "consumers": [{
                        "path": "frontend/apps/web/src/router/index.ts",
                        "token": "model: entry.model",
                    }],
                })
        errors = guard.consumer_evidence_errors(Path("/nonexistent"), matrix)
        self.assertTrue(any("removal gate" in error for error in errors))

    def test_cache_key_must_bind_product_context_and_principal_signature(self) -> None:
        context_keys = (
            "product_key",
            "base_product_key",
            "edition_key",
            "delivery_product_key",
            "delivery_base_product_key",
            "delivery_edition_key",
        )

        def cache_source(keys):
            return (
                "class ScProductPolicy:\n"
                "    @tools.ormcache(\n"
                "        \"self.env.cr.dbname\",\n"
                "        \"self.env.user.id\",\n"
                "        \"self.env.company.id\",\n"
                "        \"tuple(self.env.context.get('allowed_company_ids') or ())\",\n"
                "        \"self.env.su\",\n"
                "        \"tuple((key, str(self.env.context.get(key) or '')) for key in "
                + repr(tuple(keys))
                + ")\",\n"
                "        \"self._sc_route_authority_cache_key()\",\n"
                "    )\n"
                "    def published_route_authority(self):\n"
                "        return {}\n"
            )

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            release = root / "addons/smart_core/models/release_management.py"
            release.parent.mkdir(parents=True)
            release.write_text(cache_source(context_keys), encoding="utf-8")
            runtime = root / "addons/smart_core/delivery/runtime_route_authority.py"
            runtime.parent.mkdir(parents=True)
            runtime.write_text(
                "def principal_group_signature(env):\n"
                "    try:\n"
                "        return 'signature'\n"
                "    except Exception as exc:\n"
                "        raise RuntimeError('signature unavailable') from exc\n",
                encoding="utf-8",
            )
            tests = root / (
                "addons/smart_core/tests/"
                "test_principal_group_signature_request_scope_orm.py"
            )
            tests.parent.mkdir(parents=True)
            tests.write_text(
                "test_native_implied_group_without_xmlid_invalidates_cached_authority\n"
                "test_transient_resolution_failure_is_not_cached_as_denial\n"
                "test_unavailable_signature_bypasses_cached_authority\n",
                encoding="utf-8",
            )
            self.assertEqual(guard.cache_identity_errors(root), [])

            release.write_text(
                cache_source(tuple(key for key in context_keys if key != "edition_key")),
                encoding="utf-8",
            )
            errors = guard.cache_identity_errors(root)
        self.assertTrue(any("edition_key" in error for error in errors), errors)

    def test_signature_failure_cannot_fall_back_to_an_empty_cache_key(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            release = root / "addons/smart_core/models/release_management.py"
            release.parent.mkdir(parents=True)
            release.write_text(
                "class ScProductPolicy:\n"
                "    @tools.ormcache(\n"
                "        \"self.env.cr.dbname\", \"self.env.user.id\", \"self.env.company.id\",\n"
                "        \"tuple(self.env.context.get('allowed_company_ids') or ())\",\n"
                "        \"self.env.su\",\n"
                "        \"tuple((key, str(self.env.context.get(key) or '')) for key in "
                "('product_key', 'base_product_key', 'edition_key', "
                "'delivery_product_key', 'delivery_base_product_key', "
                "'delivery_edition_key'))\",\n"
                "        \"self._sc_route_authority_cache_key()\",\n"
                "    )\n"
                "    def published_route_authority(self):\n"
                "        return {}\n",
                encoding="utf-8",
            )
            runtime = root / "addons/smart_core/delivery/runtime_route_authority.py"
            runtime.parent.mkdir(parents=True)
            runtime.write_text(
                "def principal_group_signature(env):\n"
                "    try:\n"
                "        return 'signature'\n"
                "    except Exception:\n"
                "        return ''\n",
                encoding="utf-8",
            )
            tests = root / (
                "addons/smart_core/tests/"
                "test_principal_group_signature_request_scope_orm.py"
            )
            tests.parent.mkdir(parents=True)
            tests.write_text(
                "test_native_implied_group_without_xmlid_invalidates_cached_authority\n"
                "test_transient_resolution_failure_is_not_cached_as_denial\n"
                "test_unavailable_signature_bypasses_cached_authority\n",
                encoding="utf-8",
            )
            errors = guard.cache_identity_errors(root)
        self.assertTrue(any("must not fall back" in error for error in errors), errors)

    def test_scenario_user_projection_must_remove_only_the_compile_mirror(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            files = {
                "addons/smart_core/delivery/navigation_contract_compiler.py": (
                    'navigation["scenario_surface"] = scenario_surface\n'
                    'provided_nav = scenario_surface.get("nav")\n'
                ),
                "addons/smart_core/core/system_init_payload_builder.py": (
                    'if not isinstance(data, dict) or contract_mode != "user":\n'
                    "    return data\n"
                ),
                "addons/smart_core/tests/test_system_init_payload_builder_semantics.py": (
                    "test_user_response_removes_scenario_nav_mirror_and_keeps_centers\n"
                    "test_non_user_response_keeps_scenario_nav_mirror\n"
                ),
                "frontend/apps/web/src/app/scenarioSurface.ts": (
                    "export function parseScenarioSurface(raw: unknown) {\n"
                    "  return Array.isArray(tree.centers) ? tree.centers : null;\n"
                    "}\n"
                    "export function searchScenarioSurface() {}\n"
                ),
            }
            for relative, text in files.items():
                path = root / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(text, encoding="utf-8")
            errors = guard.scenario_boundary_errors(root)
        self.assertTrue(any('scenario_surface.pop("nav", None)' in error for error in errors))


if __name__ == "__main__":
    unittest.main()
