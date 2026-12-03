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

This batch does not yet retire direct `form_policy_json` runtime structure injection.
The next batch must:

1. Generate or migrate product-release `view_orchestration` form baselines for every
   capability currently depending on category form policy.
2. Prove explicit product-release or tenant-runtime structure wins without losing
   category-owned mandatory business fields.
3. Add a compatibility audit that identifies any remaining form, field, label,
   visibility or grouping decision still sourced from `form_policy_json`.
4. Remove the legacy structure source only after clean-install, upgrade and affected
   page behavior agree.

## Rollback

Revert the batch commit to restore tenant CRUD on the capability catalog, remove the
product-definition model exclusion from generic configuration walks, and restore the
previous business-configuration cache version and routing map.
