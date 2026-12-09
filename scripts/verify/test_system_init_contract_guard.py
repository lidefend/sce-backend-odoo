from __future__ import annotations

import copy
import unittest

import yaml

from scripts.verify import system_init_contract_guard as guard


class TestSystemInitContractGuard(unittest.TestCase):
    def test_interface_field_extraction_ignores_nested_properties(self):
        source = """
export interface AppInitResponse {
  required: string;
  nested: {
    ignored: string;
  };
  optional?: number;
}
"""
        self.assertEqual(
            guard._interface_fields(source, "AppInitResponse"),
            {"required", "nested", "optional"},
        )

    def test_current_contract_is_governed(self):
        self.assertEqual(guard.collect_errors(), [])

    def schema(self):
        return yaml.safe_load(guard.SCHEMA_PATH.read_text(encoding="utf-8"))

    def test_client_boundary_requires_a_single_lifecycle_disposition(self):
        schema = copy.deepcopy(self.schema())
        schema["x-sce-client-lifecycle"]["startup"].remove("product_version")
        errors = guard.client_boundary_errors(schema)
        self.assertTrue(any("missing client lifecycle disposition" in error for error in errors), errors)

        schema = copy.deepcopy(self.schema())
        schema["x-sce-client-lifecycle"]["diagnostic"].append("product_version")
        errors = guard.client_boundary_errors(schema)
        self.assertTrue(any("declared in both" in error for error in errors), errors)

    def test_startup_fields_require_live_consumer_evidence(self):
        schema = copy.deepcopy(self.schema())
        schema["x-sce-client-consumers"].pop("user")
        errors = guard.client_boundary_errors(schema)
        self.assertTrue(any("$.user" not in error and "user must declare" in error for error in errors), errors)

        schema = copy.deepcopy(self.schema())
        schema["x-sce-client-consumers"]["product_version"][0]["token"] = "result.removed_field"
        errors = guard.client_boundary_errors(schema)
        self.assertTrue(any("consumer token is missing" in error for error in errors), errors)

        schema = copy.deepcopy(self.schema())
        schema["x-sce-client-consumers"]["user"][0]["mode"] = "declared"
        errors = guard.client_boundary_errors(schema)
        self.assertTrue(any("mode must be one of" in error for error in errors), errors)

    def test_consumer_tokens_ignore_comments_and_type_declarations(self):
        self.assertTrue(
            guard._consumer_token_errors(
                "fixture.ts",
                "// result.user\nconst value = payload.user;",
                "result.user",
            )
        )
        self.assertTrue(
            guard._consumer_token_errors(
                "fixture.ts",
                "interface Fixture { User: string; }\nconst value = 1;",
                "User:",
            )
        )
        self.assertEqual(
            guard._consumer_token_errors(
                "fixture.ts",
                "const value = result.user;",
                "result.user",
            ),
            [],
        )

    def test_on_demand_field_cannot_be_boot_required(self):
        schema = copy.deepcopy(self.schema())
        schema["required"].append("workspace_home")
        errors = guard.client_boundary_errors(schema)
        self.assertTrue(any("cannot be boot-required" in error for error in errors), errors)

    def test_backend_only_fields_cannot_gain_an_undeclared_session_read(self):
        schema = self.schema()
        errors = guard.backend_only_session_errors(
            schema,
            "const value = result.intents; const cast = result.edition_runtime;",
        )
        self.assertTrue(any("backend-only but Session reads result.intents" in error for error in errors), errors)
        self.assertTrue(any("edition_runtime" in error for error in errors), errors)

    def test_backend_only_read_forms_are_detected(self):
        schema = self.schema()
        snippets = (
            "const value = result.intents;",
            "const value = result?.intents;",
            "const value = result['intents'];",
            'const value = result["intents"];',
            "const { intents } = result;",
            "const { intents: startupIntents } = result;",
            "const source = result; const value = source.intents;",
            "const source = result; const value = source?.intents;",
            "const source = result; const startup = source; const value = startup.intents;",
            "const source = result; const startup = source; const value = startup?.intents;",
        )
        for snippet in snippets:
            with self.subTest(snippet=snippet):
                errors = guard.backend_only_session_errors(schema, snippet)
                self.assertTrue(
                    any("backend-only but Session reads result.intents" in error for error in errors),
                    errors,
                )

        ignored = guard.backend_only_session_errors(
            schema,
            """
// result.intents
/* result?.intents */
interface AppInitResponse {
  intents: string[];
}
const value = payload.intents;
""",
        )
        self.assertFalse(any("backend-only" in error for error in ignored), ignored)

    def test_json_schema_and_declared_mode_rules_must_match(self):
        schema = copy.deepcopy(self.schema())
        schema["x-sce-contract-modes"]["user"]["forbidden"].append("feature_flags")
        errors = guard.mode_rule_errors(schema)
        self.assertTrue(any("contract mode user differs" in error for error in errors), errors)

    def test_object_carriers_require_explicit_additional_properties_policy(self):
        schema = copy.deepcopy(self.schema())
        schema["properties"]["nav_meta"].pop("additionalProperties")
        errors = guard.object_policy_errors(schema)
        self.assertTrue(any("$.nav_meta must declare additionalProperties" in error for error in errors), errors)

        schema = copy.deepcopy(self.schema())
        schema["properties"]["record_context"]["additionalProperties"] = "open"
        errors = guard.object_policy_errors(schema)
        self.assertTrue(any("must be boolean or a schema object" in error for error in errors), errors)

        schema = copy.deepcopy(self.schema())
        schema["$defs"]["version"].pop("additionalProperties")
        errors = guard.object_policy_errors(schema)
        self.assertTrue(any("$defs.version must declare additionalProperties" in error for error in errors), errors)

    def test_object_policy_recurses_through_definitions_arrays_and_combinators(self):
        schema = copy.deepcopy(self.schema())
        schema["$defs"]["scenarioSurface"]["properties"]["tree"]["properties"]["centers"]["items"].pop(
            "additionalProperties"
        )
        errors = guard.object_policy_errors(schema)
        self.assertTrue(
            any(
                "$defs.scenarioSurface.properties.tree.properties.centers.items "
                "must declare additionalProperties" in error
                for error in errors
            ),
            errors,
        )

        schema = copy.deepcopy(self.schema())
        schema["$defs"]["composedPolicyProbe"] = {
            "allOf": [{"type": "object"}],
            "anyOf": [{"type": "object"}],
        }
        errors = guard.object_policy_errors(schema)
        self.assertTrue(
            any(
                "$defs.composedPolicyProbe.allOf[0] must declare additionalProperties" in error
                for error in errors
            ),
            errors,
        )
        self.assertTrue(
            any(
                "$defs.composedPolicyProbe.anyOf[0] must declare additionalProperties" in error
                for error in errors
            ),
            errors,
        )

    def test_local_decoder_bindings_must_be_complete_and_live(self):
        schema = copy.deepcopy(self.schema())
        schema["x-sce-local-decoder-bindings"].pop("scene_ready_contract")
        errors = guard.local_decoder_binding_errors(schema)
        self.assertTrue(any("local decoder bindings must be exactly" in error for error in errors), errors)

        schema = copy.deepcopy(self.schema())
        schema["x-sce-local-decoder-bindings"]["record_context"]["tokens"] = [
            "decodeRemovedRecordContext(data.record_context)"
        ]
        errors = guard.local_decoder_binding_errors(schema)
        self.assertTrue(any("consumer token is missing" in error for error in errors), errors)


if __name__ == "__main__":
    unittest.main()
