from __future__ import annotations

import copy
import json
import unittest
from unittest.mock import patch

from scripts.verify import business_entry_ownership_guard as guard
from scripts.verify import backend_business_fact_model_audit as model_audit


class BusinessEntryOwnershipGuardTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = json.loads(guard.REGISTRY.read_text(encoding="utf-8"))

    def test_repository_registry_passes(self):
        self.assertEqual(guard.validate(self.registry), [])

    def test_native_model_extension_is_detected_as_implemented(self):
        self.assertIn("res.users", guard._detected_models())

    def test_shared_fact_model_drift_fails_closed(self):
        registry = copy.deepcopy(self.registry)
        spec = next(item for item in registry["ownership_specs"] if item.get("entry_bindings"))
        spec["entry_bindings"][1]["fact_model"] = spec["entry_bindings"][0]["fact_model"]
        errors = guard.validate(registry)
        self.assertTrue(any("distinct fact model" in item for item in errors), errors)

    def test_frontend_fact_authority_fails_closed(self):
        registry = copy.deepcopy(self.registry)
        spec = next(item for item in registry["ownership_specs"] if item.get("entry_bindings"))
        spec["authority_carriers"].append("frontend/apps/web/src/fake.ts")
        errors = guard.validate(registry)
        self.assertTrue(any("outside frontend" in item for item in errors), errors)

    def test_dispatch_workspace_cannot_become_fact_owner(self):
        registry = copy.deepcopy(self.registry)
        spec = next(item for item in registry["ownership_specs"] if item.get("separation_policy") == "transient_dispatch_only")
        binding = spec["entry_bindings"][0]
        binding["entry_model"] = binding["fact_models"][0]
        errors = guard.validate(registry)
        self.assertTrue(any("must not own a business fact" in item for item in errors), errors)

    def test_contract_source_isolation_action_is_governed(self):
        registry = copy.deepcopy(self.registry)
        spec = next(item for item in registry["ownership_specs"] if item.get("source_isolation_actions"))
        spec["source_isolation_actions"][0]["required_domain_tokens"].append("missing_source_token")
        errors = guard.validate(registry)
        self.assertTrue(any("source-isolation action definition drifted" in item for item in errors), errors)

    def test_tax_action_requires_an_explicit_isolation_domain(self):
        definitions = guard._xml_record_definitions()
        action_id = "action_sc_tax_deduction_registration_user"
        for node in definitions[action_id]:
            for domain in node.findall("field[@name='domain']"):
                node.remove(domain)
        with patch.object(guard, "_xml_record_definitions", return_value=definitions):
            errors = guard.validate(self.registry)
        self.assertIn(
            f"project_special_tax_deduction_scope source-isolation action definition drifted: {action_id}",
            errors,
        )

    def test_explicit_family_owner_precedes_heuristic_classifier(self):
        rows = [
            {
                "path": "addons/smart_construction_core/models/core/example.py",
                "model": "sc.example.payment",
                "inherit": None,
                "fields": [],
                "buckets": ["core"],
                "model_family": "unclassified",
                "universal_carrier_fit": "review_required",
            }
        ]
        family_registry = {
            "families": [
                {
                    "family": "document admin payroll and office operations",
                    "owned_models": ["sc.example.payment"],
                }
            ]
        }
        model_audit.apply_registered_family_ownership(rows, family_registry)
        self.assertEqual(
            rows[0]["model_family"],
            "document admin payroll and office operations",
        )


if __name__ == "__main__":
    unittest.main()
