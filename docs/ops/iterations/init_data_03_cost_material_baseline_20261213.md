# INIT-DATA-03 Cost Codes and Material Baseline

## Identity and boundary

- Baseline: `225ff87e51e5674ffca24e526bb17ee7a9354e0c`
- Branch: `feature/init-data-03-cost-material-baseline-20261213`
- Formal Product Layer: P1 industry initialization facts
- Module: `smart_construction_core`, with existing Scene target consumption
- Standard vs User-Specific: shared cost/material categories plus optional company material reference template
- State: active, implementation pending

This batch does not alter cost formulas, inventory valuation, accounting,
approval, frontend runtime or Demo business data. No pre-release database migration
is included.

## Required responsibility

| Gate | State | Entry | Reason |
| --- | --- | --- | --- |
| exact base/head identity | required | Git preflight | Always |
| product facts | required | `make verify.product.fact_closure.orm` | Sole product iteration proof |
| initialization audit | required | static, standard and demo audit entries | Source facts and installed facts change |
| remote integration | required | exact-head PR CI | Publication and merge gate |
| scheduled release | excluded | none | No release or deployment selected |

## Initial source findings

- `project.cost.code` already supports code uniqueness, parent hierarchy, type and active status.
- `MAT` and `MACH` currently have no standard XML declaration and are created on demand by
  `_get_or_create_standard_code`.
- The existing helper reactivates an inactive standard code when runtime collection calls it.
- The native material catalog model, form, action, menu, ACL and `material.catalog` scene
  all exist. This batch keeps it as an atomic capability menu and does not mix it into
  the scenario product menu source.
- The missing scenario product-navigation entry is recorded separately in
  [scene_material_catalog_responsibility_gap_20261213.md](scene_material_catalog_responsibility_gap_20261213.md)
  and remains owned by the scene responsibility topic.
- Material categories have no standard core fixture.
- `project.material.plan` requires a material catalog and copies `spec_model/uom_text`;
  its relational `uom_id` still derives from the technical product and must be inspected separately.
- Demo cost fixtures duplicated the same global codes (`LAB`, `MAT`, etc.). They now
  reference the Core standard cost codes instead of creating parallel records.

## Planned delivery

- 8 parent and 21 child standard cost codes.
- 10 standard `product.category` material groups.
- A 23-row optional company material import template with no price, inventory,
  supplier, brand or historical transaction facts.
- Existing material catalog menu/action/form verified as the atomic
  `material.catalog.open` capability chain.
- Scenario product-navigation inclusion is not claimed closed in this batch.
- Single product fact closure test for installed hierarchy, atomic material capability,
  material entry/form and optional template structure.
- Demo budget, cost ledger and scenario references consume the Core cost codes.

## Material specification and unit findings

- Material display names now include code and specification so same-name/different-spec
  records remain distinguishable in relation selectors.
- Switching a material on a draft plan line replaces the previous specification instead
  of retaining the old material's specification.
- `sc.material.catalog` still stores its unit as text (`uom_text`) and has no relational
  `uom_id`; a plan line's relational `uom_id` comes from the technical product. This
  remaining calculation-facing unit binding gap is recorded for a later schema decision
  and is not expanded into a cost/inventory mechanism refactor in this batch.

## Validation evidence

| Check | Result | Evidence |
| --- | --- | --- |
| `make verify.product.fact_closure.orm` | PASS, 1 test, 0 failed | `.runtime/test-baseline/1797152675907478476/odoo.log`; `database_installation` and `installed_facts_to_generated_contract` |
| `make verify.init_data.fact_inventory.static` | PASS, 17 tests, 5,335 facts | `.runtime/agent-runs/INIT-DATA-03-COST-MATERIAL-BASELINE-20261213/init-data-static-final.log` |
| `make verify.init_data.standard.orm` | PASS | 10 modules; forbidden modules 0; forbidden XMLIDs 0; model mismatches 0; unexplained orphans 0 |
| `make verify.init_data.demo.orm` | module install PASS; known seed failure retained | Demo XML installs cleanly; `demo_full` still fails at the existing `demo_audit` membership dependency |

Static, standard and demo evidence all bind source digest
`a1d624e8a4138b9ef40b50cc8df2fa680bba01280f15c2ec24c494435bc6958b`.
Both installed-fact files contain exactly the 29 target cost codes and 10 material
categories. No company material catalog is installed by the standard product itself.

## Evidence

Logs are kept under `.runtime/` and excluded from Git. Final generated initialization
evidence is stored under `docs/audit/init_data_01/`.

## Status

Implementation and local validation are complete. Commit, single-PR publication,
exact-head CI and review remain pending. Mainline, deployment and user acceptance are
not claimed.
