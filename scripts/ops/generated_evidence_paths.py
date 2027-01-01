"""Canonical tracked outputs owned by the generated-evidence refresh entry."""

GENERATED_EVIDENCE_PATHS = (
    "addons/smart_construction_core/data/formal_business_product_menu_policy_v1.json",
    "addons/smart_construction_core/data/formal_business_product_menu_policy_v1.json.sha256",
    "addons/smart_construction_core/data/product_menu_source.json",
    "addons/smart_construction_core/data/product_primary_center_baseline_v1.json",
    "addons/smart_construction_core/data/scenario_product_surface.json",
    "addons/smart_construction_core/data/tenant/scoped_business_models.v1.json",
    "addons/smart_construction_core/security/sc_data_scope_ceiling_generated.xml",
    "addons/smart_core/core/system_init_contract_schema_generated.py",
    "config/frontend/role_surface_exposure_declarations_v1.json",
    "config/product_menu_contract_v1.json",
    "config/product_scenario_organization_v1.json",
    "contracts/generated/contract-registry.json",
    "docs/audit/guard_registry/guard_registry.json",
    "docs/contract/exports/intent_catalog.json",
    "docs/contract/exports/scene_catalog.json",
    "docs/architecture/p0_contract_producer_01/contract_v2_field_descriptor.schema.json",
    "docs/audit/init_data_01/init_data_fact_inventory.csv",
    "docs/audit/init_data_01/init_data_fact_inventory.json",
    "docs/audit/init_data_01/init_data_fact_inventory.md",
    "docs/frontend_productization/rendering-detail/component-professionalization-inventory-v1.json",
    "docs/frontend_productization/rendering-detail/official-design-alignment-inventory-v1.json",
    "docs/frontend_productization/rendering-detail/visual-projection-inventory-v1.json",
    "docs/product/product_scenario_organization_v1.md",
    "frontend/packages/schema/src/systemInitContract.generated.ts",
    "scripts/verify/baselines/formal_business_product_menu_policy_v1.json",
    "scripts/verify/baselines/formal_business_product_menu_policy_v1.json.sha256",
    "contracts/generated/contract_structure_fingerprint.json",
    "docs/audit/test_coverage_registry/test_coverage_registry.json",
    "docs/engineering_convergence/complexity_budget_report.md",
    "docs/engineering_convergence/e2e_journey_matrix.md",
    "docs/engineering_convergence/github_remote_execute.sh",
    "docs/engineering_convergence/github_remote_execution_plan.md",
    "docs/engineering_convergence/module_dependency_map.md",
    "docs/engineering_convergence/p4_p0_03_contract_form_split_evidence.md",
    "docs/engineering_convergence/split_plan_queue.md",
    "docs/engineering_convergence/test_inventory.csv",
    "docs/engineering_convergence/test_inventory_summary.md",
    "docs/frontend_productization/decision-authority-inventory-v1.json",
    "docs/frontend_productization/rendering-detail/component-driver-takeover-inventory-v1.json",
    "addons/smart_core/core/contract_runtime/domain_field_semantics_generated.py",
    "addons/smart_core/core/contract_runtime/semantic_registry_generated.py",
    "frontend/apps/web/src/app/presentation/industry_renderer_manifest.generated.ts",
    "frontend/apps/web/src/app/presentation/semantic_registry.generated.ts",
)

GENERATED_EVIDENCE_PATH_SET = frozenset(GENERATED_EVIDENCE_PATHS)


def validate_staged_outputs(root, tree, paths):
    """Only whole generated files or a producer's exact mixed-file edit may enter the index."""
    import json
    import subprocess
    import sys

    sys.path.insert(0, str(root))
    from scripts.verify import contract_schema_declaration_sync as schema
    from scripts.audit import build_scenario_product_organization as scenario

    examples = set(schema.example_files())
    rejected = []
    for name in paths:
        path = root / name
        prior = subprocess.run(
            ["git", "ls-tree", tree, "--", name], capture_output=True, check=True
        ).stdout
        mode = b"100755" if path.is_file() and path.stat().st_mode & 0o111 else b"100644"
        expected_mode = prior.split()[0] if prior else b"100644"
        if not path.is_file() or path.resolve() != path or mode != expected_mode:
            rejected.append(name)
            continue
        if name in GENERATED_EVIDENCE_PATH_SET:
            continue
        if path not in {schema.LIFECYCLE, scenario.SEED_OUTPUT} and path not in examples:
            rejected.append(name)
            continue
        if not prior:
            rejected.append(name)
            continue
        original = subprocess.check_output(["git", "show", f"{tree}:{name}"]).decode()
        if path == scenario.SEED_OUTPUT:
            surface = json.loads(scenario.SURFACE_OUTPUT.read_bytes())
            expected = scenario.render_installation_seed(original, surface)
        elif path == schema.LIFECYCLE:
            expected = schema.render_declaration(original, schema.derived_declaration())
        else:
            seal = schema.derived_example_integrity(original, schema.load_lifecycle_authority())
            expected = schema.render_example_declaration(original, schema.derived_declaration())
            expected = schema.render_example_integrity(expected, seal)
        if expected.encode() != path.read_bytes():
            rejected.append(name)
    return rejected


if __name__ == "__main__":
    import os
    import sys
    from pathlib import Path

    names = [os.fsdecode(name) for name in sys.stdin.buffer.read().split(b"\0") if name]
    if names:
        rejected = validate_staged_outputs(Path.cwd(), sys.argv[1], names)
        if rejected:
            sys.exit("Unexpected generated edits:\n" + "\n".join(rejected))
