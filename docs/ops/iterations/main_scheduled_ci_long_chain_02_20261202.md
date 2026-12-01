# Mainline scheduled CI long-chain repair, batch 2 (2026-12-02)

## Exact identity

- Repository: `sce-backend-odoo`
- Baseline main: `bb4cbf9d07681c96fe08aa36efc865cdfe742e2a`
- Parent scheduled repair PR: #1094
- Failed operator full audit: `46734515242`, `46734529555`,
  `46734541334`, `46734554385`, `46734571933`, `46734589778`

## Responsibility declaration

- Formal Product Layer: P0 + P4
- Layer Target: temporal field contract projection and scheduled-CI verification guards
- Module: `scripts/verify`, `addons/smart_core/utils`, `addons/smart_core/tests`
- Standard vs User-Specific: repository delivery mechanism
- Why Here: canonical native field projection owns temporal authority; the v2
  guards are stale and the focused ORM test client omits its active renderer.
- Why Not Elsewhere: native action renderer capability fail-closed behavior is
  correct and must not be weakened.
- Blast Radius: native date/datetime descriptor projection, two guard literals
  and one focused ORM test payload.

## Observed root failures

| Producer | First effective failure | Classification |
| --- | --- | --- |
| `professional_quality_checks` | `verify.unified_page_contract.v2.intent`: expected retired `UiContractHandler` | validation tool defect |
| `backend_impact_suite / backend_suite (3)` | `test_form_contract_declares_current_page_field_settings_action`: explicit `web_pc` capabilities omitted `view.form.v1` | test fixture defect |
| `frontend_release_gate` | settlement `date_request` child descriptor has no temporal declaration | P0 contract projection defect |
| `professional_quality_checks` | v2 web consumer guard still expects the retired three collection view types | validation tool defect |

`release_candidate_gate` is downstream of the two producer failures.

## Required gate preflight

| Gate | State | Owner target | Reason |
| --- | --- | --- | --- |
| exact base/head identity | passed | Git identity | Exact main resolved |
| owning module baseline coverage | required | affected smart_core contracts plus remote module baseline | P0 projection change |
| existing affected test family | required | focused `TestOdooNativeAlignmentBoundaries` method | Exact scheduled failure |
| focused changed tests | required | focused ORM method | Non-zero proof |
| native temporal descriptor | required | `verify.p0_contract_producer.p0a.backend_unit` | P0 descriptor proof |
| contract/schema consumer | required | `verify.unified_page_contract.v2.professional_backend` | Contract V2 consumer |
| frontend lint/type/build | excluded | not applicable | No frontend source |
| runtime/browser journey | excluded | not applicable | No user-visible source |
| remote required gates | required | exact-head PR CI | Publication and merge |

## Repair

1. `native_field_descriptor.py` now owns the dependency-free canonical
   date/datetime temporal projection. The governance helper imports that same
   function, so subview and native widget descriptors cannot drop temporal
   authority.
2. The v2 intent guard follows the current `UiContractV2Handler`.
3. The v2 web consumer guard follows the current navigation view-type set.
4. The focused form-settings ORM client declares the complete `web_pc` renderer
   and base contract capabilities.
5. Assembled-contract cache inputs were re-pinned at cache version `v169`, and
   the incremental planner routes the web guard to its owning target.

## Local verification

All evidence is bound to baseline/current dirty candidate
`bb4cbf9d07681c96fe08aa36efc865cdfe742e2a`.

| Entrypoint | Result | Evidence |
| --- | --- | --- |
| `verify.unified_page_contract.v2.intent` | PASS | `.runtime/agent-runs/MAIN-SCHEDULED-CI-LONG-CHAIN-02-20261202/intent-guard-final2.log` |
| `verify.unified_page_contract.v2.assembler` | PASS, 18 tests | `.runtime/agent-runs/MAIN-SCHEDULED-CI-LONG-CHAIN-02-20261202/assembler-guard-final2.log` |
| `verify.unified_page_contract.v2.professional_backend` | PASS, 353 tests | `.runtime/agent-runs/MAIN-SCHEDULED-CI-LONG-CHAIN-02-20261202/professional-backend-contract-final2.log` |
| `verify.unified_page_contract.v2.web_consumer` | PASS, 11 tests | `.runtime/agent-runs/MAIN-SCHEDULED-CI-LONG-CHAIN-02-20261202/web-consumer-final2.log` |
| `verify.p0_contract_producer.p0a.backend_unit` | PASS, 33 tests | `.runtime/agent-runs/MAIN-SCHEDULED-CI-LONG-CHAIN-02-20261202/p0-native-descriptor-final2.log` |
| `verify.frontend.dev.incremental.unit` | PASS, 316 tests | `.runtime/agent-runs/MAIN-SCHEDULED-CI-LONG-CHAIN-02-20261202/incremental-planner-final2.log` |
| `verify.ci.scheduled_gates` | PASS, 130 tests | `.runtime/agent-runs/MAIN-SCHEDULED-CI-LONG-CHAIN-02-20261202/scheduled-gates-final2.log` |
| focused form-settings ORM method | PASS, 1 test | `.runtime/agent-runs/MAIN-SCHEDULED-CI-LONG-CHAIN-02-20261202/focused-form-settings-orm-final.log` |
| `ci.local.iteration` | PASS, 22 required targets | `.runtime/agent-runs/MAIN-SCHEDULED-CI-LONG-CHAIN-02-20261202/local-iteration-rerun4.log` |
| `ci.delivery.freeze.prepare` | PASS; generated reports current | `.runtime/agent-runs/MAIN-SCHEDULED-CI-LONG-CHAIN-02-20261202/freeze-prepare-final.log` |

All seven registered run checks are reusable with unchanged inputs and original
log hashes.

## Current state

- Batch: `verification_pending` until freeze, clean commit and exact-head PR CI.
- Mainline: `not_run`.
- Scheduled release: `not_run`; the prior exact-main full audit failed and is
  historical input, not a current pass.
- Deployment/user acceptance: not applicable.
