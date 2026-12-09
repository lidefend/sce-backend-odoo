# Web Frontend Contract V2 Route Runtime Matrix V1

Date: 2026-12-09

Layer Target: Frontend Architecture Guard

Module: `frontend/apps/web`

Reason: lock the single Contract V2 product page ingress after the legacy route split was retired.

## Product Route Matrix

| Route | Product Runtime | Contract Source | Batch A Decision |
| --- | --- | --- | --- |
| `/p/:sceneKey` | `ContractPageRoute` | `ui.contract.v2` scene contract | the only product ingress; choose `ActionView` for collection pages and `ContractFormPage` for form pages after backend render-kind resolution |

## Non-Product Runtime Matrix

| Runtime | Current Status | Required Boundary |
| --- | --- | --- |
| `/a/:actionId`, `/f/:model/:id`, `/r/:model/:id` | retired product paths | must not return; all business navigation resolves through `/p/:sceneKey` |
| `ContractFormRoute.vue` | retained only as an internal split-evidence carrier, not router ingress | must not become a product route again |
| `RecordView.vue` | removed after record pages converged on `ContractFormPage` | retired delegate must not return |
| `ModelFormPage.vue` | removed after form pages converged on `ContractFormPage` | retired wrapper must not return |
| `ModelListPage.vue` | legacy redirect shell | remove after route migration or keep diagnostics-only |
| `unifiedPageContractLitePilot.ts` | transitional lite pilot | formal version harness only, not product default |
| `unifiedPageContractLite.ts` with `legacy_default` | transitional compatibility fallback | retire or isolate under explicit compat mode |

## Runtime Ownership

| Concern | Current Default Owner | Target Owner |
| --- | --- | --- |
| contract load | `ContractV2Client` through `ContractPageRoute` | `ContractV2Client` |
| normalized page state | `ContractV2Store` | `ContractV2Store` |
| reads/writes/actions | `ContractV2Runtime` | `ContractV2Runtime` |
| relation behavior | declared v2 relation actions/data sources | declared v2 relation actions/data sources |
| permission/action visibility | backend v2 status/action availability | backend v2 status/action availability |
| rendering | page-specific collection/form renderer selected by backend render kind | pure `ContractV2Renderer` registry |

## Guard Policy

`scripts/verify/web_contract_v2_frontend_architecture_guard.py` enforces this matrix in two modes:

- debt-lock mode: existing deviations are reported and bounded; count growth fails.
- strict mode: all listed deviations must be zero.

The strict mode switch is:

```bash
WEB_CONTRACT_V2_ARCH_GUARD_STRICT=1 python3 scripts/verify/web_contract_v2_frontend_architecture_guard.py
```

Batch A keeps debt-lock mode as the default because cleanup is not yet complete. Later cleanup batches should reduce the allowed counts, then enable strict mode in CI when the default product path is pure v2.
