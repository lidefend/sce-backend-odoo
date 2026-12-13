# INIT-DATA-02 Project, Contract and Supplier Baseline

## Identity and boundary

- Baseline: `2974681329e2b37333155110596a696dd16d12b5`
- Branch: `feature/init-data-02-project-contract-supplier-20261213`
- Formal Product Layer: P1 industry initialization facts
- Module: `smart_construction_core`, with Seed/Demo references updated to consume the product facts
- Standard vs User-Specific: standard product defaults
- State: active, dirty scope allowed during implementation

This batch implements the B group of INIT-Design-v1. It changes no project or supplier
model field, contract mechanism, approval rule, sequence, frontend runtime or Demo
business record. Cost, material, approval and numbering design remain outside this PR.

## Required responsibility

| Gate | State | Entry | Reason |
| --- | --- | --- | --- |
| exact base/head identity | required | Git preflight | Always |
| owning module baseline | replaced by owner ruling | `make verify.product.fact_closure.orm` | The owner declares this sole product proof |
| focused product facts | required | same entry | Installed facts and generated contract are reconciled in one test |
| initialization audit | required | static, standard and demo audit targets | The changed declarations and installed facts affect the audit evidence |
| remote integration | required | exact-head PR CI | Publication and merge gate |
| scheduled release | excluded | none | No release or deployment is selected |

## Planned source changes

- Nine `project_type` facts use `sc.dictionary`; the other-engineering type is last.
- Existing direct and joint `project_category` records remain unchanged as the two
  `operation_strategy` mappings.
- Two contract directions and eight contract categories are product-owned facts.
- Six expense-contract categories retain their current technical codes.
- Six supplier types remain unchanged.
- The 60-day payment term becomes Chinese-labelled while retaining 100 percent due
  after 60 days.
- Seed no longer independently creates overlapping project or contract direction facts.
- Core owns the contract dictionary facts on a clean install. No pre-release XMLID
  migration is shipped and no `.191 -> .192` database upgrade is treated as a supported path.

## Product facts

| Dimension | New-install result |
| --- | --- |
| Project types | 9 records: `PT_BUILD` through `PT_OTHER`, other engineering last |
| Operating models | 2 unchanged categories: direct and joint |
| Contract directions | 2 unchanged records: `BASE_CONTRACT_OUT` and `BASE_CONTRACT_IN` |
| Contract categories | 8 records: construction plus seven `CC_*` categories |
| Expense-contract categories | 6 unchanged technical codes |
| Supplier types | 6 unchanged records |
| Placeholder project dimensions | 0 installed records |
| 60-day payment term | Chinese name and note; one 100-percent line due after 60 days |

## New-install behavior and pre-release handling

| Fact | Original identity | New install | Pre-release historical database |
| --- | --- | --- | --- |
| Project types | No product records | Create the nine Core records | Not a supported upgrade target; rebuild a clean product database |
| Direct/joint categories | `smart_construction_core.dict_project_category_*` | Keep names, codes and mapping | Not a supported upgrade target; rebuild a clean product database |
| Contract directions/categories | Three Seed XMLIDs and one category | Core creates all ten records | Not a supported upgrade target; rebuild a clean product database |
| Placeholder project type/category | `BASE_PROJECT_TYPE`, `BASE_PROJECT_CATEGORY` | Do not create | Not carried into clean product databases; no historical mapping |
| Expense-contract categories | Six Core XMLIDs | Keep codes and sequence | Not a supported upgrade target; rebuild a clean product database |
| Supplier types | Six Core XMLIDs | Keep codes, names and sequence | Not a supported upgrade target; rebuild a clean product database |
| 60-day term | `smart_construction_core.account_payment_term_60days` | Chinese product content | Not migrated from pre-release English data; rebuild the clean database |

This pre-release batch deliberately carries no migration code. Practice and pre-release
databases remain unchanged; using the new initialization facts requires a clean database.
The seven settlement-stage XMLIDs remain updateable while the six expense-contract
categories alone retain `noupdate`.

## Pre-release data policy

| Stage | Initialization-data policy |
| --- | --- |
| Current product-development stage | Initialization facts may be reorganized and obsolete compatibility code removed; isolate or rebuild databases |
| First-release freeze | Freeze the formal initialization baseline and validate a clean installation |
| After the first customer goes live | Own data protection, incremental upgrade, historical compatibility and migration |

No historical XMLID ownership transfer, duplicate-code reconciliation or `.191 -> .192`
upgrade validation belongs to this batch.

## Evidence

Original command logs are recorded under `.runtime/agent-runs/` and excluded from Git.
Generated audit facts are stored under `docs/audit/init_data_01/`.
The commit hook refreshed the content-bound complexity budget, dependency map and
split-plan queue because the tested candidate surface changed; those generated
reports are included in the same candidate.

The first product-fact attempt installed successfully but failed the payment-term
note assertion because Odoo normalized the HTML field as `<p>…</p>`. This was a
validation-tool assumption defect, recorded as `PIT-142`; the assertion now
normalizes the installed note with `html2plaintext` while retaining exact name and
calculation checks.

| Check | Result | Evidence |
| --- | --- | --- |
| `make verify.product.fact_closure.orm` | PASS, 1 test, 0 failed | `.runtime/test-baseline/1797148912957015080/odoo.log`; obligations `database_installation` and `installed_facts_to_generated_contract` |
| `make verify.init_data.fact_inventory.static` | PASS, 17 unit tests; 5,305 facts | `.runtime/agent-runs/INIT-DATA-02-PROJECT-CONTRACT-SUPPLIER-20261213/init-data-static-r1-revision.log` |
| `make verify.init_data.standard.orm` | PASS | `.runtime/agent-runs/INIT-DATA-02-PROJECT-CONTRACT-SUPPLIER-20261213/init-data-standard-r1-revision.log`; 10 modules; forbidden modules 0; forbidden XMLIDs 0; model mismatches 0; unexplained orphans 0 |
| `make verify.init_data.demo.orm` | command PASS; known seed failure retained | `.runtime/agent-runs/INIT-DATA-02-PROJECT-CONTRACT-SUPPLIER-20261213/init-data-demo-r1-revision.log`; Demo XML facts install with forbidden modules 0 and unexplained orphans 0; existing `seed=failed` remains out of this standard-product batch |

The standard installed-fact CSV independently reports exactly 9 project types,
2 project categories, 2 contract directions, 8 contract categories and no
`BASE_PROJECT_TYPE` or `BASE_PROJECT_CATEGORY` placeholder rows.

The static, standard and demo evidence all bind the same source digest
`d3473a97d01bb491d237f77d2c8f8fe9505a851c064c088370aedda57009f923`.
The standard reconciliation records the six expense-contract categories with
`noupdate=True` and all seven settlement stages with `noupdate=False`.

## Status

The R1 revision is implemented and locally validated. Updating PR #1259 and its
exact-head remote CI remains pending; the prior CI result belongs to the superseded
pre-revision head. Mainline, deployment and user acceptance are not claimed.
