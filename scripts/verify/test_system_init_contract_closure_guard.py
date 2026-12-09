from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from scripts.verify import system_init_contract_closure_guard as guard


class SystemInitContractClosureGuardTest(unittest.TestCase):
    def test_current_repository_closes_the_final_backlog_boundaries(self) -> None:
        self.assertEqual(guard.closure_errors(), [])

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

    def test_cache_key_must_bind_company_and_principal_signature(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            release = root / "addons/smart_core/models/release_management.py"
            release.parent.mkdir(parents=True)
            release.write_text(
                '@tools.ormcache("self.env.user.id")\n'
                "def published_route_authority(self):\n"
                "    return {}\n",
                encoding="utf-8",
            )
            tests = root / (
                "addons/smart_core/tests/"
                "test_principal_group_signature_request_scope_orm.py"
            )
            tests.parent.mkdir(parents=True)
            tests.write_text("", encoding="utf-8")
            errors = guard.cache_identity_errors(root)
        self.assertTrue(any("self.env.company.id" in error for error in errors))
        self.assertTrue(any("principal_group_signature" in error for error in errors))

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
