# CI presentation-label fast lane

## Boundary

This P4 mechanism only changes CI lane selection. It does not change product
runtime behavior, required workflow names or protected merge policy.

## Qualification rule

A PR qualifies only when:

1. every product path is an XML file below an addon `views/` directory;
2. every XML file exists in both PR base and head;
3. the parsed XML semantic trees are identical;
4. all XML attributes, element text and element tail text are identical except
   native presentation-label slots;
5. the only presentation-label slots are a `string` attribute or an inherited
   view `<attribute name="string">` text value inside an `ir.ui.view` or
   `<template>`;
6. at least one presentation-label value differs;
7. every non-product path is bounded agent/goal/run or iteration bookkeeping.

Any hierarchy, record ID, field name, model, action, context, domain, group,
permission, readonly, invisible or text change is ineligible.

## Validation

- Risk classifier positive and negative unit tests.
- Real temporary-git diff proving a string-only change qualifies.
- Mixed-product and structural changes must remain standard/high risk.

## Status

- Original baseline: `0a2face17c52f5608811dbfb6cf812d0f7533a56`
- Synchronized target baseline: `e308ff51cd6cc2ee2d045435503ca449d30b6e9c`
- Branch: `feature/ci-presentation-label-fast-lane-20261129`
- Local targeted: PASS
  - `verify.ci.orm_selection.unit`: 96 tests
  - `verify.ci.workflow.contract`: 554 tests
  - `verify.ci.execution_alignment.orders`: three execution orders, 323
    cases each
  - `verify.frontend.dev.incremental.unit`: 302 tests
- Generated evidence preparation and preflight: PASS
- Real PR #1051 diff proof:
  `qualified=true`, reason `native_view_string_labels_only`
- Remote integration: pending exact-head required PR CI
- Product runtime and database validation: excluded because this P4 change only
  selects an existing CI lane.

The synchronized #1052 run exposed a test-only package-import alias mismatch:
the test patched the top-level helper while the package-imported classifier used
`scripts.ci.native_view_label_scope`. The tests now bind to the classifier's
actual helper module and the local target exercises package imports before push.
