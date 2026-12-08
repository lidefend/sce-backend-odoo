# CONTRACT-GOVERNANCE-01 first-batch audit

## Identity and boundary

- Repository: `sce-backend-odoo`
- Baseline: `931c0b08d065554192223f156aa1e15d2e85bd96` (`origin/main` at audit alignment)
- Branch: `audit/CONTRACT-GOVERNANCE-01-20261208`
- Worktree: `/home/lidefend/workspace/sce-backend-odoo-contract-governance-01`
- Formal product layer: P0 contract governance
- Scope: CG-01 through CG-06, read-only audit deliverables

## Exclusions

- Product source, schema, frontend, runtime configuration and database changes
- CG-07 through CG-13
- PR creation, deployment and user acceptance
- Historical system.init payload substitution

## Evidence sources

1. Current `origin/main` source tree at the exact baseline SHA.
2. Matching user-provided system.init payload, when its exact artifact path is available.
3. Existing schemas, decoders, guards and tests in the same source tree.

## Current state

Audit context registered on the aligned mainline tree. The initial e846 bootstrap
commit was replayed through the governed branch sync from old HEAD
`0066f8d58e900df5086a130cab3fdb7273b1def9` to new HEAD
`cf9099859c964ca8c69d6ea9546e4d8017fc4f0e`, with recovery bundle
`.git/codex-recovery/branch-sync/audit-CONTRACT-GOVERNANCE-01-20261208-0066f8d58e900df5086a130cab3fdb7273b1def9.bundle`.
Trace and matrix production pending.

## First-batch artifacts

- `docs/audit/contract_governance_01/contract_inventory.md`
- `docs/audit/contract_governance_01/contract_inventory.json`
- `docs/audit/contract_governance_01/contract_producer_consumer_map.md`
- `docs/audit/contract_governance_01/contract_authority_matrix.md`
- `docs/audit/contract_governance_01/contract_authority_matrix.json`
- `docs/audit/contract_governance_01/system_init_field_usage_matrix.csv`
- `docs/audit/contract_governance_01/system_init_payload_reduction_report.md`
- `docs/audit/contract_governance_01/contract_schema_coverage_matrix.csv`
- `docs/audit/contract_governance_01/system_init_schema_design.md`
- `docs/audit/contract_governance_01/navigation_authority_audit.md`
- `docs/audit/contract_governance_01/route_authority_field_usage_matrix.csv`

## Confirmed findings

1. `capability_groups` embeds full capability copies. The current frontend uses
   group metadata and drops nested capability objects.
2. Scenario Surface receives a second nav copy from
   `_sync_scenario_surface_routes`; the frontend consumes only `tree.centers`.
3. The platform release gate is copied into `nav_meta`,
   `edition_runtime.diagnostics` and `navigation.meta`.
4. Top-level `nav` is a second carrier beside `navigation.nav`; the startup
   consumer uses `navigation.nav`.
5. `workspace_home.page_orchestration` is not read by the current Home
   composable, while Home page identity/order is read from
   `page_contracts.home`.
6. Current Route Authority code still copies `domain` and `context` to action
   metadata and ActionView reads action-meta context/domain. Older route field
   layering documentation cannot be treated as current deletion approval.
7. `denied_actions` is required by backend route validation and remains a
   first-class admission bucket.
8. `system.init` has no complete JSON Schema runtime validation and no complete
   frontend runtime decoder.

## Evidence limitation

The matching current `system.init` JSON was not present in the shared filesystem.
Owner-reported counts and byte sizes are recorded in the reduction report as
`owner_reported`; they were not independently reverified. No historical payload
was substituted.

## Validation

| Entry | Result | Evidence / classification |
| --- | --- | --- |
| `make verify.agent.resume.unit` | PASS, 77 tests | `.runtime/agent-runs/CONTRACT-GOVERNANCE-01-20261208/agent_resume.log` |
| JSON parse and CSV width checks | PASS | Both JSON files parse; all three CSVs have a consistent 7-column width |
| `git diff --check` | PASS | No whitespace errors |
| Product-source scope | PASS | No diff under `addons/`, `frontend/`, `contracts/` or `scripts/` relative to `931c0b08…` |
| `make verify.backend.contract_lifecycle.authority` | PASS, 60 tests; 8/8 dimensions; score 100 | `.runtime/agent-runs/CONTRACT-GOVERNANCE-01-20261208/contract_lifecycle_authority.log` |
| `make verify.unified_page_contract.v2.guard_inventory` | PASS | `.runtime/agent-runs/CONTRACT-GOVERNANCE-01-20261208/upgc_guard_inventory.log` |
| `make verify.navigation.publication_consumers.unit` | PASS | `.runtime/agent-runs/CONTRACT-GOVERNANCE-01-20261208/navigation_publication_consumers.log` |
| `make verify.docs.inventory verify.docs.links verify.docs.temp_guard verify.docs.product_boundary` | PASS | `.runtime/agent-runs/CONTRACT-GOVERNANCE-01-20261208/docs_independent.log` |
| `python3 scripts/verify/docs_contract_sync.py` | PASS | `.runtime/agent-runs/CONTRACT-GOVERNANCE-01-20261208/docs_contract_sync.log` |
| `make verify.docs.all` | FAILED, validation tool defect | `identity_architecture_audit_guard` hard-codes baseline `2a99f01c…`; it treats current main evolution to `931c0b08…` as 814 product-source changes. Log: `.runtime/agent-runs/CONTRACT-GOVERNANCE-01-20261208/docs.log` |
| `make verify.native_scene.inventory.unit` | FAILED, baseline/evidence defect | Current main's tracked native Scene inventories are stale. This is unrelated to the documentation-only diff. |

The stale identity guard is PIT-017: validation tools must not use an obsolete
baseline to classify current-main evolution as a product regression. No guard or
product source was weakened in this batch.

## Handoff state

- First-batch audit deliverables are complete.
- The current `system.init` sample gap prevents independent confirmation of the
  owner-reported byte/count metrics.
- No remediation is authorized from this batch.
- Next action: obtain the matching current payload, revalidate those metrics and
  submit the evidence package for independent review.
