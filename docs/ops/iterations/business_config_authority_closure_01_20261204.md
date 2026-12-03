# Business Configuration Authority Closure 01 - 2026-12-04

## Product Result

This topic separates four configuration authorities that currently overlap:

1. Product capability definitions: owned by the product and read-only to tenants.
2. Enterprise enablement: owned by the enterprise configuration administrator and limited to published scenarios or capabilities.
3. Low-code runtime configuration: owned by the enterprise/integration administrator and limited to declared runtime presentation or policy.
4. Enterprise business data and dictionaries: owned by the enterprise and maintained through their dedicated business models.

The first batch prevents undeclared editing of product-definition models and presents the business capability catalog as a read-only product reference in enterprise initialization.

## Layer Boundary

| Item | Declaration |
| --- | --- |
| Formal Product Layer | P0 with P1 capability facts and P3 runtime-authoring governance |
| Layer Target | Product-definition model classification, capability catalog entry, low-code editor exclusion |
| Module | `smart_core`, `smart_construction_core` |
| Standard vs User-Specific | Construction industry standard |
| Why Here | `smart_core` owns generic configuration boundaries; `smart_construction_core` owns capability definitions and enterprise product configuration |
| Why Not Elsewhere | Frontend inference, client source claims, or generic ORM forms must not create a second authority |
| Blast Radius | Business category action/view/ACL, generic form settings, generic write guards, enterprise init entry and boundary documentation |

## Initial Findings

- `sc.business.category.form_policy_json` is a runtime form-structure source separate from `ui.business.config.contract`.
- `sc.business.category` and `sc.product.scenario` are product-definition models but are not classified by the generic business-config runtime model guard.
- The enterprise initialization page exposes the full business-category editor.
- Business configuration administrators currently have full CRUD on business categories.

## First Batch

- Classify product-definition models in the shared backend boundary utility.
- Exclude those models from generic form-settings injection and generic data-write delegation.
- Make the capability catalog read-only to enterprise configuration administrators.
- Present the action/form as a read-only business capability catalog while keeping
  the stable menu identity for subsequent published-source migration.
- Keep enterprise initialization able to inspect the catalog and enable published business scenarios, without editing global definitions.
- Route the changed authority and view files to their existing non-zero incremental
  checks so the local planner cannot treat them as unmapped.

## Explicit Follow-up

The migration that makes `ui.business.config.contract` the sole run-time form structure authority and retires direct `form_policy_json` structure injection is not silently claimed by this batch. It requires a generated product-release baseline, compatibility readout and affected-page acceptance in a later batch.

## Verification

Executed against baseline `ecd1860508c74dd047b500e8fdced752f87349a8`:

- `make verify.business_config.unit`: PASS, 204 tests.
- `make local.test.test MODULE=smart_core TEST_TAGS=/smart_core:TestOdooNativeAlignmentBoundaries`:
  PASS, 80 tests, including the new product-definition form-settings exclusion.
- `PYTHONPATH=. python3 -m unittest scripts.verify.test_frontend_dev_incremental`:
  PASS, 344 tests, including authority-path routing.
- `make verify.unified_page_contract.v2.assembler`: PASS after re-pinning cache
  inputs and advancing to `ui-contract-v2-demand-driven-snapshot-v185`.
- `make ci.local.iteration`: PASS, 35 affected targets, `unmappedPathCount=0`.

The original logs are under
`.runtime/agent-runs/CONFIG-AUTHORITY-CLOSURE-01-20261204/` and the local incremental
receipt is `.runtime/frontend-dev-validation/executions/20261203T231403Z-1331786-498668444/receipt.json`.

## Remaining Work

Analysis for the second batch established that `ui.business.config.contract` cannot
replace category policy by Action alone: several categories intentionally share one
Action while retaining different business semantics. Removing category policy would
therefore collapse valid business distinctions.

The second batch closes this by making `form_policy_json` an explicit P1
`product_release` policy with `fallback_only` structure semantics:

- category policy remains product-owned and tenant read-only;
- mandatory fields, field visibility, labels and semantic groups remain available;
- explicit product-release or tenant-runtime form structure always wins over the
  category fallback;
- the runtime contract publishes its source status, authority layer and fallback mode;
- shared Actions retain category-specific business semantics without duplicating menus.

## Second Batch

- Added a shared `business_category_policy_authority()` contract in the backend
  configuration boundary module.
- Annotated category-derived business form policies with:
  `source_status=product_release`,
  `authority_layer=P1_industry_standard_business_policy`,
  `tenant_editable=false`, and `structure_mode=fallback_only`.
- Annotated category fallback form structures with the same provenance and
  `explicit_structure_wins=true`.
- Preserved explicit product-release and tenant-runtime form structure as the
  higher-priority authority.
- Added regression coverage for the source authority and the fallback-only rule.
- Advanced the assembled contract cache to
  `ui-contract-v2-demand-driven-snapshot-v186`.

Second-batch verification:

- `verify.business_config.unit`: PASS, 205 tests.
- `python3 addons/smart_core/tests/test_ui_contract_v2_boundaries.py`: PASS, 185 tests.
- `local.test.test MODULE=smart_construction_core TEST_TAGS=/smart_construction_core:TestContractHandlingPagePolicy`:
  PASS, 6 tests.
- `verify.unified_page_contract.v2.assembler`: PASS after re-pinning cache inputs.
- `make ci.local.iteration`: PASS, 35 affected targets,
  receipt `.runtime/frontend-dev-validation/executions/20261203T232801Z-1428926-29686314/receipt.json`.

Clean frozen candidate verification:

- candidate: `refactor/business-config-authority-20261204@032bf5af1c9dc8c4d79df1b3993ad3c49a6989f7`
- worktree state: clean
- `make ci.local.iteration`: PASS, 35 required targets with 20 unchanged
  results resumed and 15 affected targets executed,
  receipt `.runtime/frontend-dev-validation/executions/20261203T233309Z-1470863-284158278/receipt.json`
- original log:
  `.runtime/agent-runs/CONFIG-AUTHORITY-CLOSURE-01-20261204/ci-local-iteration-clean-032bf5af1.log`

## Remote Integration Recovery - PR 1120

The first exact-head PR run executed all product tests successfully but one backend
shard failed while recording receipts:

- ORM: 536 tests, 0 failures.
- mixed Python: 13, 18 and 185 tests, 0 failures.
- failure: `ValueError: scope plan identity or target mismatch`.

Classification: `validation_tool_defect`. Focused plans publish
`focused_python_files`, but `backend_test_receipt.scope_reference()` only counted
ORM task executions or module membership. A mixed Python execution therefore had
no exact membership identity even though it ran from the frozen plan.

The receipt resolver now:

- matches a non-empty execution to the exact Python file stem in
  `focused_python_files` for the same module;
- fails closed for an unplanned Python execution;
- does not fall back to module-only membership when an execution is supplied.

Recovery verification:

- `PYTHONPATH=scripts/ci python3 -m unittest scripts.ci.test_backend_test_receipt`:
  PASS, 83 tests.
- `make verify.ci.workflow.contract`: PASS, 581 tests.
- new permanent pitfall: `PIT-095`.

## Rollback

Revert the batch commit to restore tenant CRUD on the capability catalog, remove the
product-definition model exclusion from generic configuration walks, and restore the
previous business-configuration cache version and routing map.
