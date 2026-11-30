# Native QWeb semantic contract

## Identity

- Baseline: `61bfc0e213a2ace413bb61953dc5b62bcc777dc4`
- Branch: `fix/native-qweb-semantic-contract-20261130`
- Formal Product Layer: P0 platform kernel product
- Layer Target: Native QWeb semantic projection and Contract V2 consumption
- Module: `smart_core`

## Correction

The earlier audit phrasing that treated QWeb itself as non-executable was
incorrect. The actual boundary is:

- raw QWeb markup is not executed by the Vue runtime;
- the QWeb structure is projected into semantic facts;
- Contract V2 composes those facts into an executable business surface;
- the standard frontend consumes the resulting contract.

## Target shape

```text
QWeb structure
  -> canonical semantic facts
  -> business view orchestration
  -> Contract V2
  -> standard frontend components
```

The canonical semantic facts include display-field order, data-dependency
fields, actions, includes, control-flow expressions and template identity.
Kanban and Activity consume the same representation.

The QWeb semantic projection is backend-only. The frontend receives the existing
Contract V2 shape and has no QWeb-specific branch:

- Template display-field order is projected into standard list-profile columns;
- calculation and condition dependencies remain in the requested field set, so
  semantic presentation never causes the frontend to drop required data;
- QWeb field references are projected into standard field descriptors;
- Activity keeps its standard field occurrences and template node semantics;
- no raw QWeb markup or `qwebSemantics` block crosses the runtime boundary;
- no frontend source change is required for this unification.

## Implementation

- Added the P0 `native_qweb_semantics.py` projector.
- Kanban and Activity parsers attach the canonical semantic projection.
- Kanban Contract V2 uses projected field order for its existing `columns`.
- Activity retains its standard `fieldOccurrences` and `template` contract.
- The raw `record.<field>` regex path was removed from contract assembly.
- The assembled contract cache was advanced to v153 and re-pinned.

The projection is exercised against the real industry Kanban surfaces:

- project dashboard Kanban display order and grouped-lane semantics;
- project lifecycle Kanban display fields from both native templates;
- dependency-only fields stay loadable without polluting visible card order.

## Validation

- `make verify.native_advisory.unit`: PASS, 17 guards plus 59 tests.
- `make verify.unified_page_contract.v2.assembler`: PASS, including the
  display-order/dependency-field distinction.
- `make verify.unified_page_contract.v2.schema`: PASS.
- `make verify.view.orchestration_boundary_guard`: PASS.
- `make ci.local.iteration`: PASS after the remote harness correction, all 26
  required targets executed with no failed, blocked or not-run target.

The first incremental attempt exposed two verification findings, both corrected
before the passing receipt: the semantic walker flattened each node subtree more
than once, and the P0 source-evidence hash pins still represented the prior
candidate. Neither was waived or hidden by a retry.

The first exact-head PR run (`d1ebc345b9e14bc9fdd0d9994b859605313cce3d`)
then exposed a third validation-layer defect: under the real Odoo test process,
the offline assembler loader reused an already-loaded `contract_runtime` module
without package search paths, causing seven setup errors. The product QWeb tests
passed. The loader now explicitly registers `contract_runtime.__path__`; a new
exact-head PR run is required and the failed result remains recorded.

The repaired candidate `3761a3497df50a4e68498a5d6d9b32a7190f68cf`
then passed all applicable exact-head checks: 14 successful, 4 policy-scoped
skips and 0 failures.

## Closeout

- PR #1074 merged by squash as
  `1d2a1acc072f47b4186f0c5fb87bb8685b1b0d6b`.
- Remote `main` contained the merge commit after readback.
- The topic branch and `NATIVE-QWEB-CONTRACT-01` active-run binding are retired
  after the closeout bookkeeping PR.
- `NATIVE-QWEB-CONTRACT-01` is completed.
- Deployment: not run.
- Product/user acceptance: not run.

The workspace is left clean on the current mainline, waiting for the successor
task.
