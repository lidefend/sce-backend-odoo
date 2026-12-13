# MATERIAL-UOM-01 Native UoM and Material Product Identity

## Identity and boundary

- Baseline: `c4f034ebe65f3544be59e66b289363d392b949e8`
- Branch: `feature/material-uom-native-facts-20261213`
- Formal Product Layer: P1 construction industry material facts
- Module: `smart_construction_core`
- Standard vs User-Specific: shared native UoM references and optional company material catalogs
- State: active, implementation and targeted runtime proof passed; publication pending

The batch reuses native `uom.uom`, `product.product`, product categories and native
conversion behavior. It does not introduce a custom UoM dictionary or conversion
engine, does not redesign stock valuation or cost formulas, and does not migrate
historical or persistent databases.

## Current facts

- `sc.material.catalog.uom_text` is free text and cannot participate in conversion.
- Material catalog records have no active product identity; legacy promoted-product
  fields are unused.
- `project.material.plan.line` can allocate the shared
  `SC-SYSTEM-DEFAULT-MATERIAL` product after a catalog has been selected.
- The plan-line UoM category constraint explicitly skips records that have a catalog.
- Procurement, acceptance, inbound/outbound and settlement lines carry native
  product/UoM relations, but their catalog onchange/default paths do not consistently
  bind them to the selected catalog product and UoM.

## Acceptance

- 23 template rows import native unit XMLIDs and create distinct company-scoped
  products.
- C30 concrete remains `12 m3` through plan and purchase-request preparation.
- Switching C30/m3 to HRB400E Phi16/t replaces specification, product and UoM.
- A 2,000 kg steel line resolves to 2 t through native weight-category conversion
  and preserves a 7,000 amount at 3.5 per kg.
- Cross-category unit changes are rejected.
- Phi16 and Phi20 reference distinct product identities.
- Static, installed and generated-contract facts reconcile through the sole product
  closure proof.

## Validation responsibility

| Gate | State | Entry | Reason |
| --- | --- | --- | --- |
| exact base/head identity | required | Git preflight | Always |
| product facts | required | `make verify.product.fact_closure.orm` | Sole product iteration proof |
| initialization audit | required | static, standard and demo audit entries | Template and initialization facts change |
| remote integration | required | exact-head PR CI | Publication and merge gate |
| scheduled release | excluded | none | No release or deployment selected |

## Status

Implementation is complete for the declared surface. The clean-install product fact
closure passed `database_installation` and
`installed_facts_to_generated_contract`; mainline integration, deployment and user
acceptance are not claimed.

## Validation evidence

| Check | Result | Evidence |
| --- | --- | --- |
| Python syntax for changed models/tests/tools | PASS, 18 files compiled in memory | command output retained in the batch session |
| `make verify.init_data.fact_inventory.static` | PASS, 17 tests, 5,336 facts | `.runtime/agent-runs/MATERIAL-UOM-01-NATIVE-UOM-20261213/init-data-static-r1.log` |
| `make verify.agent.ledger.unit` | PASS | 18 tests; `.runtime/agent-runs/MATERIAL-UOM-01-NATIVE-UOM-20261213/agent-ledger-final.log` |
| `make verify.product.fact_closure.orm` | PASS, 1 test, 0 failed | `.runtime/test-baseline/1797175347494643798/odoo.log`; fresh template installation |
| `make verify.init_data.standard.orm` | module/readback PASS | record facts 4,771; forbidden modules 0; forbidden XMLIDs 0; model mismatches 0; unexplained orphans 0 |
| `make verify.init_data.demo.orm` | module/readback PASS; known Seed failure retained | record facts 5,336; forbidden modules 0; forbidden XMLIDs 0; model mismatches 0; unexplained orphans 0; `seed=failed` |
| `make verify.test.coverage.registry` | PASS, 21 tests | 252 tag groups all gated or dispositioned |
| `make verify.product_view_structure.contract.unit` | PASS, 26 tests | changed material plan/catalog views |

### PR CI remediation

The first exact-head `public_guard` run reported `RH018/BANK_ACCOUNT_PATTERN` on
the two modified synthetic Demo XML blobs. The values are pre-existing demo
placeholders, but changing those files changed their immutable blob IDs, so the
prior exact exemptions no longer matched. The registry now adds only:

- `s70_daily_business_surface/10_daily_business_records.xml`
  blob `14fe322138f67cb5d953758dcf8c6d5c52e8d1a7`;
- `s86_tender_rental_finance_surface/10_tender_rental_finance_records.xml`
  blob `853c2ce4b859ec239845de934bc72d6e2e0f86fc`.

Both are `PD003/BANK_ACCOUNT_PATTERN` synthetic Demo fixture exemptions. No
scanner rule, directory, wildcard or real-data exemption was added.

Static, standard and Demo evidence share source digest
`5b04097b5677d429d735fa7edcf6ea647b7903d1d593a50619e8afcb78ceb9b1`.
The standard database contains no forced company material catalog; the 23-row template
remains optional. Demo catalog source records now carry native UoM references, and the
080 steel catalog reuses its existing native product identity.

### Review R1 remediation

- Acceptance-to-inbound preparation derives the source price UoM from the purchase
  order or purchase request and applies native `_compute_price()` when the accepted
  unit differs. The real `action_load_acceptance_lines()` path verifies 2 t at
  3,500 per t received as 2,000 kg and preserves a 7,000 amount.
- Supplier cumulative-return checks convert current and historical return quantities
  into the source inbound UoM, compare with native rounding, validate source
  product/catalog identity, and aggregate multiple lines for the same source.
- Product creation and synchronization occur only during material-catalog create/write.
  Business users cannot set or replace `product_id`; business paths only read and
  validate the linked product.
- `uom_po_id` supports an independent purchase unit within the same native UoM
  category while `uom_id` remains the stock unit.
- Material plan lines require the exact product linked by the material catalog, and
  `product_id` is protected after the plan leaves draft.

### Review R2 remediation

- Product binding now uses a private server-side method carrying a non-serializable
  Python context token. A normal material user can create a catalog and have the
  product identity bound, while specifying, replacing or clearing `product_id`
  remains forbidden.
- Inbound and return unit prices use an 8-decimal line price and round only after
  quantity multiplication through the currency. The real acceptance-to-inbound
  method verifies 2 t at 3,567.89/t received as 2,000 kg with amount 7,135.78.
- Cumulative supplier returns convert current and historical quantities with native
  `_compute_quantity(..., round=False)` and compare after aggregation. 501 kg plus
  499 kg is accepted against a 1 t source without per-line upward-rounding.
- Return source-price conversion uses native `_compute_price()` when the return unit
  changes, while preserving a manually negotiated price.

R2 changes runtime business methods and tests only. Per the owner validation rule,
the standard and Demo initialization-installation audits were not rerun for this R2
step; the sole current proof is the product-fact closure above. The initialization
digest table remains the earlier initialization-data evidence, not evidence for
these runtime business methods.

### Review R3 remediation

- Supplier-return line `create()` now fills a missing unit price directly from the
  source inbound price using the same native conversion helper as onchange.
- `write()` recalculates an automatically generated price when source or target unit
  changes, while an explicitly negotiated price remains untouched.
- Return price persistence is verified without manually invoking onchange: direct
  creation of 501 kg from 3,567.89/t stores 3.56789/kg and 1,787.51 amount, then
  survives readback.
- Batch return validation aggregates all source quantities across the complete
  confirmation recordset before comparing with already returned quantities. Two
  600 kg pending returns against a 1,000 kg source are rejected together.

R3 also changes runtime business methods and tests only. Standard and Demo
initialization-installation audits were not rerun; the current proof remains the
sole product-fact closure.

### Review R4 remediation

- `action_load_inbound_lines()` no longer submits a client-derived unit price; the
  server calculates and persists the source price as an automatic price.
- Create/write detect an unchanged auto price by comparing the submitted value with
  the current automatic value, source price, or target-unit source conversion.
  Echoing an auto price therefore does not turn it into manual negotiation.
- An explicit price different from the auto result is stored as manual. When a
  manual price changes unit without a new explicit price, its economic value is
  converted with native `_compute_price()`.
- The sole product-fact closure now covers the real load path, readback, a 1 t to
  501 kg unit change, unchanged front-end echo, and manual price unit conversion.

### Post-merge closeout

- PR #1261 source head `e7b32c7c9299db148133d9ca529a885cf9517f0b` was merged
  through the protected pull-request flow.
- The exact-head required checks completed with 13 success, 4 skipped and 0 failed.
- Main and the daily main worktree were fast-forwarded to the squash merge
  `2238cd78ffd03a4f135c500489bf8c35509e9992`.
- MATERIAL-UOM-01 is completed. The unit-system topic is frozen; no deployment,
  Practice mutation or user acceptance is claimed.
