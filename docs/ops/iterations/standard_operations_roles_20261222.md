# Standard administrative and safety-quality roles

## Identity

- Formal Product Layer: P1
- Layer Target: standard enterprise business role catalog and native capabilities
- Module: `smart_construction_core`
- Baseline: `0c8b7f625f3dec56a89ac60b376282054858c7b2`
- Branch: `feature/standard-operations-roles-20261222`

## Problem

A09 acceptance found released standard pages for certificates, policy documents,
payroll, safety and quality, but no assignable enterprise standard role carried
the required native capability groups. The controlled `business_full` identity
was the only broad role and is intentionally excluded from normal enterprise
role assignment.

## Correction

Add two least-privilege standard enterprise roles:

- “行政管理员” (`office_admin`) handles administrative documents, policy
  documents and payroll. It receives the new `office.manage` capability and
  project read access, without engineering configuration or financial
  authority.
- “安全质量管理员” (`safety_quality_manager`) handles safety and quality
  inspection, rectification and approval. It reuses the existing capability
  groups and receives project read access.

Existing standard roles are not expanded. The new roles use the existing
business-role versioning, assignment, approval and contract projection paths.

## Generated role surface

The role-surface exposure artifact is no longer maintained as a second role
list. `contract.product_menu.generate` now projects role membership, identity
groups, delivery modes, capability narrowing, pending authority and scene
delivery carriers from the existing role policy, native group graph, action
acceptance universe and authoritative navigation facts. The guard recomputes
the same projection and rejects hand drift.

## Validation correction

The first installed product-fact closure failed because the candidate granted
`office_admin` to the inactive document-archive and document-borrow actions and
menus. Those entries have no declared product consumer and are disabled by the
product administration menu policy. The correction restored those four records
to their baseline groups and retained `office_admin` only on the released
certificate, policy-document and payroll entries.

## Verification

- `make ci.local.iteration`: passed, 23 selected targets and 481 tests; the plan
  selected exactly one ORM target.
- `make verify.product.fact_closure.orm`: passed, one isolated ORM test on
  `sc_test_a666b7461ac0_8e81e72f6464`.
- The successful readback records both `database_installation` and
  `installed_facts_to_generated_contract`.
- The A09 approval role journey is excluded from this product iteration. This
  candidate does not change approval reviewer behavior, and the owner's
  product-validation ruling limits the product conclusion to maintained XML
  installation plus installed-fact reconciliation with the generated contract.
