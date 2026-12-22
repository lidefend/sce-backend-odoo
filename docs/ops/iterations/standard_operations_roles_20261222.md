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

## Independent review remediation

- `R1-01`: `office_admin` can now submit ordinary salary, subsidy and bonus
  drafts. Project salary remains limited to project operator or project manager
  authority. The role still cannot complete, reset or release payroll facts.
- `R1-02`: the shared document model now has two exact `office_admin` rules,
  one for certificate registration and one for policy documents. Archive and
  borrowing are removed from the administrator rules and from the original
  business-initiator and configuration rules; the role description no longer
  claims archive responsibility.
- `R1-03`: Release L3 business-completion validation is not a product-iteration
  gate under the owner's validation ruling. Its failure on the expanded
  candidate run is not attributed to this product change and is not used as
  product evidence.
- `R1-04`: the `ci:candidate` label was added at
  `2026-12-22T04:29:31Z` by the workspace account through
  `make candidate.required_checks.dispatch`. A fail-closed publication
  boundary now restricts that Make entry and every candidate workflow to
  formal `release/*` branches; ordinary product iterations cannot enter
  Release L3 or the full candidate matrix. The recurring failure mode is
  registered as `PIT-161`.
- The existing PR run completed without cancellation or label removal, and its
  `ci:candidate` label is preserved. The corrected local head may now be pushed
  for ordinary PR checks and independent final review.

## Second final review remediation

- `R2-01`: the construction policy-map guard now derives expected role order
  from the formal role catalog's `precedence`, using the same deterministic
  ordering and capability-role exclusion as the product resolver. Missing and
  reordered role cases remain negative tests; no 24-role list is maintained in
  the guard.
- `R2-02`: ordinary incremental selection now maps policy-map changes, the
  formal role catalog and checksum, the canonical XML product facts, the
  generated menu source and its producer to
  `verify.construction.policy_maps.unit`. Existing targets remain selected;
  additive assertions follow `PIT-162`.
- `R2-03`: the historical Release L3 and expanded frontend failures are
  registered separately in the formal v2.0.0 release checklist. Their exact
  failing assertions remain unresolved where the retained logs do not provide
  them, and none are attributed to the standard-operations role change. No
  candidate matrix was restarted.

## Verification

- The previous candidate `57aee9cf6` passed one local iteration with 23 targets
  and 481 tests; that evidence is superseded by the R1 remediation.
- R1 `make verify.product.fact_closure.orm`: passed, one isolated ORM test on
  `sc_test_a666b7461ac0_f12ac3a9b0e8`.
- R1 `make ci.local.iteration`: passed with 26 executed targets, 4 reused
  targets and 528 tests; the selected ORM set contained only
  `verify.product.fact_closure.orm`.
- The R1 unique closure verifies ordinary payroll submission, project-salary
  exclusion, manager/approval exclusion, certificate/policy document scope and
  exclusion of archive/borrowing authority.
- `verify.ci.workflow.contract`, risk-classifier and candidate-boundary negative
  tests passed, including non-release `feature/*` and `fix/*` rejection.
- The affected local plan contains exactly one ORM selector:
  `verify.product.fact_closure.orm`; Release L3 is absent.
- `make ci.delivery.freeze.prepare` and generated-evidence preflight passed after
  refreshing the complexity/split-plan reports.
- The successful readback records both `database_installation` and
  `installed_facts_to_generated_contract`.
- The final R1 rule split keeps certificate registration and policy documents
  in two exact, non-overlapping `office_admin` record rules. The administration
  wave guard now proves group coverage across those rules instead of assuming
  one action-to-one-rule identity; its path-regression coverage is registered
  as `PIT-162`.
- Final `make ci.local.iteration` passed all 33 required targets with zero reuse
  and 1056 tests. The plan contained exactly one ORM target,
  `verify.product.fact_closure.orm`, and `candidateEvidence=false`.
- Final unique product closure passed 1/1 on disposable database
  `sc_test_a666b7461ac0_2c5b43bfa938` with scope
  `8cd164dfde6b268d5402c741dc0f22670db5a28a9a04af5364b35f787c6ef887`;
  both `database_installation` and
  `installed_facts_to_generated_contract` are present.
- R2 `make verify.construction.policy_maps.unit` passed 12 tests and both split
  guards. The precedence projection was also verified against a mutated catalog
  so the test cannot pass from a copied role list. The failure mode is
  registered as `PIT-163`.
- R2 `make verify.release.v2_0_0.checklist.guard` passed after registering the
  historical release-verification follow-ups.
- Final R2 `make ci.local.iteration` passed all 34 required targets with zero
  reuse and 1069 tests. It included 12 construction-policy tests, 391
  incremental-selection tests and the unique product-fact ORM.
- The R2 unique product closure passed 1/1 on disposable database
  `sc_test_a666b7461ac0_08b5de0aa3d7` with the same 24-role scope and matched
  installed facts; `candidateEvidence=false` throughout.
- The A09 approval role journey is excluded from this product iteration. This
  candidate does not change approval reviewer behavior, and the owner's
  product-validation ruling limits the product conclusion to maintained XML
  installation plus installed-fact reconciliation with the generated contract.
