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
- Template relation uses `category_id/id` XMLID mapping and is exercised through the
  existing native `ApiDataImportHandler`.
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
- Switching with stale caller-supplied specification/unit values also replaces them with
  the new material values; a genuinely different explicit specification remains editable.
- `sc.material.catalog` still stores its unit as text (`uom_text`) and has no relational
  `uom_id`; a plan line's relational `uom_id` comes from the technical product. This
  remaining calculation-facing unit binding gap is recorded for a later schema decision
  and is not expanded into a cost/inventory mechanism refactor in this batch.
- The independent next-priority record is
  [material_uom_fact_unification_gap_20261213.md](material_uom_fact_unification_gap_20261213.md).
  The follow-up was implemented by MATERIAL-UOM-01 in
  [material_uom_01_native_uom_20261213.md](material_uom_01_native_uom_20261213.md)
  after this batch merged.

## Validation evidence

| Check | Result | Evidence |
| --- | --- | --- |
| `make verify.product.fact_closure.orm` | PASS, 1 test, 0 failed | `.runtime/test-baseline/1797155533750977161/odoo.log`; `database_installation` and `installed_facts_to_generated_contract` |
| `make verify.init_data.fact_inventory.static` | PASS, 17 tests, 5,335 facts | `.runtime/agent-runs/INIT-DATA-03-COST-MATERIAL-BASELINE-20261213/init-data-static-r1-remediation.log` |
| `make verify.init_data.standard.orm` | PASS | `.runtime/agent-runs/INIT-DATA-03-COST-MATERIAL-BASELINE-20261213/init-data-standard-r1-remediation.log`; 10 modules; forbidden modules 0; forbidden XMLIDs 0; model mismatches 0; unexplained orphans 0 |
| `make verify.init_data.demo.orm` | module install PASS; known seed failure retained | `.runtime/agent-runs/INIT-DATA-03-COST-MATERIAL-BASELINE-20261213/init-data-demo-r1-remediation.log`; Demo XML installs cleanly; `demo_full` still fails at the existing `demo_audit` membership dependency |

Static, standard and demo evidence all bind source digest
`23449a67a5e17f640c357f4f15f08efd12dc0f33873be5a3d9db44b080b02846`.
Both installed-fact files contain exactly the 29 target cost codes and 10 material
categories. No company material catalog is installed by the standard product itself.

### R1 material import and switching remediation

- The malformed `category_id/.id` template header was corrected to `category_id/id`.
- The sole product fact closure test imports all 23 rows through the existing native
  import adapter and verifies owner company, category relation, code, name, specification
  and unit readback, with zero prices or project ownership.
- Replaying the same idempotency key returns the committed receipt and keeps 23 records.
  A new idempotency key with the same file creates another 23 records: request idempotency
  is not business-level catalog deduplication.
- Switching from C30 concrete to Φ16 steel while sending the old C30/m³ values results in
  Φ16/t after save/readback. Quantity-only edits preserve current material data, and an
  explicit different specification remains editable.
- The negative assertion that permanently required the atomic material catalog menu to be
  absent from the scenario product source was removed. The atomic capability remains
  positively verified, while the scenario gap remains separately recorded.

### R2 CI status alignment

- The scenario organization unit test now expects `GAP-01` to remain
  `deferred_scene_responsibility`, matching the generator, generated payload and
  material-catalog responsibility record.
- The generated organization document now defines that status explicitly: the atomic
  capability exists, while scenario ownership, order and product-navigation publication
  are still owned by the separate scene responsibility topic.
- The other four gap statuses retain their strict assertions.
- `make verify.product.scenario.organization.unit` passed 16 tests.
- `make ci.local.iteration` first failed closed because the changed audit-test path was
  not yet registered in this run. The run scope was updated to include that exact P4 test
  path before retrying; no product source or initialization evidence was changed.
- The retry passed `verify.agent.ledger.unit` with 18 tests, then stopped on the existing
  `descriptor_conformance` failure in the reused `smart_construction_bundle` template:
  three `SCENE_NATIVE_TARGET_NOT_AUTHORIZED` cases. Its original log is
  `.runtime/frontend-dev-validation/executions/20261213T104148Z-2137269-527682299/verify.p0_contract_producer.p0a.descriptor_conformance.log`.
  This is a separately attributed local mechanism/template failure, not an R2 product
  failure and not a passed check. The planner expansion is associated with `PIT-134`
  and requires a separate P4 selector-policy correction if reproduced independently.
- `make verify.docs.links` passed 5 tests.

## Evidence

Logs are kept under `.runtime/` and excluded from Git. Final generated initialization
evidence is stored under `docs/audit/init_data_01/`.

## Status

R2 status alignment is committed and its targeted local checks have passed. PR #1260
exact-head required CI remains pending. Mainline, deployment and user acceptance are not
claimed.
