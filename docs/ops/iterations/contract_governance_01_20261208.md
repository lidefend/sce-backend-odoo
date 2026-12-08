# CONTRACT-GOVERNANCE-01 first-batch audit

## Identity and boundary

- Repository: `sce-backend-odoo`
- Baseline: `931c0b08d065554192223f156aa1e15d2e85bd96` (`origin/main` at audit alignment)
- Branch: `audit/CONTRACT-GOVERNANCE-01-20261208`
- Worktree: `/home/lidefend/workspace/sce-backend-odoo-contract-governance-01`
- Formal product layer: P0 contract governance
- Scope: CG-01 through CG-06, read-only audit deliverables

## Exclusions

- Product source, schema, frontend and persistent database changes
- CG-07 through CG-13
- PR creation, deployment and user acceptance
- Historical system.init payload substitution

## Evidence sources

1. Current `origin/main` source tree at the exact baseline SHA.
2. A current full system.init payload captured from a disposable isolated profile.
3. Existing schemas, decoders, guards and tests in the same source tree.

## Current state

Audit context registered on the aligned mainline tree. The initial e846 bootstrap
commit was replayed through the governed branch sync from old HEAD
`0066f8d58e900df5086a130cab3fdb7273b1def9` to new HEAD
`cf9099859c964ca8c69d6ea9546e4d8017fc4f0e`, with recovery bundle
`.git/codex-recovery/branch-sync/audit-CONTRACT-GOVERNANCE-01-20261208-0066f8d58e900df5086a130cab3fdb7273b1def9.bundle`.
CG-01 through CG-06 are complete. The audit additionally captured a current full
`system.init` payload from an isolated clean validation profile.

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
- `docs/audit/contract_governance_01/system_init_sample_metrics.json`

## Confirmed findings

1. `capability_groups` embeds full capability copies. The current frontend uses
   group metadata and drops nested capability objects.
2. Scenario Surface receives a second nav copy from
   `_sync_scenario_surface_routes`; the frontend consumes only `tree.centers`.
3. The platform release gate is copied into `nav_meta`,
   `edition_runtime.diagnostics`; these two 65,989-byte copies are identical in
   the current sample. A conditional `navigation.meta` carrier is absent.
4. The prior source-only top-level `nav` candidate is closed: final user-mode
   output removes it, and the current full sample contains only `navigation.nav`.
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

Schema coverage correction:

- YAML declares 4/28 current top-level data fields.
- `AppInitResponse` declares 19 fields; 15/28 intersect the sample, 13 sample
  fields are undeclared by the type, and 4 type fields are absent from the
  sample.
- `default_route` and `workspace_home` are top-level declared. Their issue is
  internally loose shape, not duplicate top-level type declaration.
- Partial runtime decoders exist; the missing layer is a complete startup
  envelope decoder.

Capability grouping correction:

- Nested `group_sequence` is the original complete-input index `idx + 1`, not a
  group-local rank. Input `A, B, A` produces A-member values `1, 3`.
- The group object's own `sequence` is a separate contiguous `1..N` rank after
  group sorting.
- The sample finding “44 nested copies differ only by `group_sequence`” remains
  valid, but reduction must preserve the original input-index ordering.

Top-level declaration correction:

- `scene_ready_contract` and `page_contracts` are declared by YAML as object-only
  fields, but are not top-level fields of `AppInitResponse`.
- Their frontend access uses casts/local types plus partial runtime resolvers;
  this is distinct from the internally loose shapes of already-declared
  `default_route` and `workspace_home`.

## Current full sample

- Environment: `sc-contract-governance-clean/sc_contract_governance_clean`
- Candidate: `787f966906c1e8657516ad90d4deefa1d400442e`
- Identity: `base.user_admin`
- Request: Web startup, registry Scene-ready mode, `with=["workspace_home"]`
- Compact response: `468,168` bytes, 28 top-level data fields
- Capabilities: 46 top-level, 5 groups, 46 nested copies
- Scenario nav: exact 7,004-byte copy of `navigation.nav`
- Release gate: two identical 65,989-byte copies
- Role map: 13 roles, 28,264 bytes
- Scene inventory: 12 rows; Scene-ready: 5 rows; Scene subset: 1
- Full payload: `.runtime/contract-governance-01/system-init-current.json`
- Metrics: `docs/audit/contract_governance_01/system_init_sample_metrics.json`

The local nginx entry could not start because the current base local compose
template requires `/etc/nginx/sc-routes/routes.map.conf`, but the local compose
does not mount it. The sample therefore comes from the governed Odoo container
shell and proves handler output, not nginx-entry acceptance.

## Validation

| Entry | Result | Evidence / classification |
| --- | --- | --- |
| `make verify.agent.resume.unit` | PASS, 77 tests | `.runtime/agent-runs/CONTRACT-GOVERNANCE-01-20261208/agent_resume.log` |
| `make local.clean.rebuild` for isolated `smart_construction_bundle` | PASS | `.runtime/contract-governance-01/clean-rebuild-v2.log` |
| Current `SystemInitHandler.run` same-process HTTP contract path | PASS; compact 468,168 bytes | `.runtime/contract-governance-01/system-init-shell-output.log`; metadata in audit directory |
| Sparse SystemInit YAML validation of current sample | PASS with unknown top-level fields allowed | 24 actual fields are absent from YAML definitions |
| Full-sample structural assertions | PASS | `.runtime/contract-governance-01/system-init-sample-validation.log` |
| JSON parse and CSV width checks | PASS | Both JSON files parse; all three CSVs have a consistent 7-column width |
| `git diff --check` | PASS | No whitespace errors |
| Product-source scope | PASS | No diff under `addons/`, `frontend/`, `contracts/` or `scripts/` relative to `931c0b08…` |
| `make verify.backend.contract_lifecycle.authority` | PASS, 60 tests; 8/8 dimensions; score 100 | `.runtime/agent-runs/CONTRACT-GOVERNANCE-01-20261208/contract_lifecycle_authority.log` |
| `make verify.unified_page_contract.v2.guard_inventory` | PASS | `.runtime/agent-runs/CONTRACT-GOVERNANCE-01-20261208/upgc_guard_inventory.log` |
| `make verify.navigation.publication_consumers.unit` | PASS | `.runtime/agent-runs/CONTRACT-GOVERNANCE-01-20261208/navigation_publication_consumers.log` |
| `make verify.docs.inventory verify.docs.links verify.docs.temp_guard verify.docs.product_boundary` | PASS after final evidence update | `.runtime/contract-governance-01/docs-independent-final.log` |
| `python3 scripts/verify/docs_contract_sync.py` | PASS | `.runtime/agent-runs/CONTRACT-GOVERNANCE-01-20261208/docs_contract_sync.log` |
| `make verify.docs.all` | FAILED, validation tool defect | `identity_architecture_audit_guard` hard-codes baseline `2a99f01c…`; it treats current main evolution to `931c0b08…` as 814 product-source changes. Log: `.runtime/agent-runs/CONTRACT-GOVERNANCE-01-20261208/docs.log` |
| `make verify.native_scene.inventory.unit` | FAILED, baseline/evidence defect | Current main's tracked native Scene inventories are stale. This is unrelated to the documentation-only diff. |
| Contract snapshot seed/rebuild | BLOCKED by stale seed-count expectation | Source demo has 26 `project_project` rows while the seed script requires at least 50; isolated data restore itself succeeded. |
| Local nginx entry | NOT RUN / environment assembly defect | Base compose template includes the route-map path but does not mount it; no product source was changed to bypass this. |

The stale identity guard is PIT-017: validation tools must not use an obsolete
baseline to classify current-main evolution as a product regression. No guard or
product source was weakened in this batch.

## Handoff state

- First-batch audit deliverables are complete.
- The current handler-level full sample and field-level metrics are available.
- Nginx-entry acceptance remains pending because of the local route-map mount
  defect.
- No remediation is authorized from this batch.
- Next action: independent review of the current sample and CG-01 through CG-06
  evidence package before selecting remediation.
