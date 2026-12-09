# Backend Release Suites Closure 01

## Final Result

- PR: `#1190`
- Exact source HEAD: `75a0973502695ad72000fbced550806ca0cb72ad`
- Exact target base: `648f625487b05ffa5a2a5f5ac12db1436076ca66`
- Protected squash merge commit/main: `6219457531620a023655ac2517bd0723427c0328`
- Required checks: 15 successful, 0 failing; 4 checks skipped by their declared policy.
- Batch acceptance and mainline integration are complete.
- Deployment and target-environment user acceptance are not claimed.

## Identity

- Branch: `fix/backend-release-suites-closure-20261209`
- Baseline: `648f625487b05ffa5a2a5f5ac12db1436076ca66`
- Formal Product Layer: P1/P4

## Observed Failures

Exact source `4f805912e49980f781c66381ed0dcafd55869bae` was dispatched through
the three release-responsibility backend suites:

- demo: `backend_test_suite (demo)` run `48247457516`
- acceptance: `backend_test_suite (acceptance)` run `48247474733`
- product: `backend_test_suite (product)` run `48247512485`

The failures group into four owned defects and no new platform mechanism:

1. Contract V2 test callers omitted the Scene identity that formal action/menu
   delivery already requires. The production handler remains fail closed.
2. ORM tests assigned broad legacy role groups to users while production ACLs
   and selectable business capabilities had moved to explicit capability groups.
   Labor and equipment usage also retained project-capability record rules, so a
   user granted only the matching selectable capability did not receive the
   intended project-membership boundary.
3. The new SystemInit acceptance capture initializes its fixture during the
   fixture module's own post-install test load. `ir.module.module.state` is not
   yet settled to `installed`, although the governed local-test scope is valid.
4. The demo startup batching test compared two paths that now resolve no XMLID
   refs, producing `806 == 806`; it no longer discriminated batch behavior.

## Required Result

- Align labor/equipment usage record-rule ownership with the matching selectable
  capability groups.
- Update stale ORM users to the capability groups that own each tested model.
- Preserve Scene admission and provide the existing native-delegate Scene key in
  affected Contract V2 test requests.
- Allow only the governed local-test post-install state during acceptance
  fixture initialization; continue rejecting missing/uninstalled modules.
- Preserve the full SystemInit response equality while making the batching
  witness distinguish batched resolution from repeated single resolution.
- Re-run the exact failing local classes on disposable databases, then all three
  backend suites on the final exact GitHub head.

## Current State

Implementation is in progress under the same backend closure batch.

The role-authorization correction removes the Python
`business_capability_catalog.py` mapping. Enterprise role versions now select
native Odoo capability groups directly and freeze the native group closure,
inheritance graph and ACL snapshot. The retired capability-key line model is
read-only history and rejects new writes.

Focused evidence on HEAD
`648f625487b05ffa5a2a5f5ac12db1436076ca66` plus the explicit dirty scope:

- `make verify.role_capability_group_authority.unit`: 11 tests passed.
- `make verify.business_role.orm`: 123 tests passed,
  `ORM_RESULT_GUARD=PASS`,
  receipt `.runtime/test-baseline/1796810118046446496/receipt.json`.
- The passing role suite includes final Contract V2 reconciliation against
  native Menu/Action visibility, effective record capabilities and real
  ACL/record-rule allow/deny behavior.
- The capability-group metadata now carries user-facing name, surface,
  description and ordering on `res.groups`.
- The audit found four stock/purchase menus outside the capability closure.
  Material and purchase manager capability groups now compose the corresponding
  native manager groups; active business menus are reconciled back to the
  capability closure.
- Latest exact dirty candidate:
  `make verify.business_role.orm` passed 129 tests,
  `ORM_RESULT_GUARD=PASS`,
  receipt `.runtime/test-baseline/1796813214206951137/receipt.json`.
- Default-role verification now checks every business role's formally published
  menus against Action groups, target-model read ACL and the same capability
  closure used for business authorization.
- Final local iteration on the exact dirty candidate:
  `make ci.local.iteration` passed with
  `verificationPassed=true` and no blocked/unmapped targets,
  receipt `.runtime/frontend-dev-validation/executions/20261209T115510Z-3403230-502342468/receipt.json`.
- The selected backend tests include 280 affected ORM tests
  (`.runtime/test-baseline/1796816498705685163/receipt.json`),
  the role/menu authority suite (129 tests), the focused native business
  execution suite (13 tests), and cost feedback coverage (5 tests).
- The menu coverage audit found and corrected four Odoo stock/purchase menus
  outside the capability closure by composing the matching native manager
  groups into material and purchase manager capabilities.
- `make ci.delivery.freeze.prepare` passed:
  generated evidence is current, the assembler cache was re-pinned after the
  permission projection input changed, and the candidate is ready for exact-head
  commit, remote PR integration and required checks.
- The first publication preflight correctly failed closed because the exact backend
  planner lacked runtime-input mappings for the native role metadata and
  equipment/labor/quality capability tests. The mappings now bind those inputs to
  `verify.role_native_execution.orm`; that focused target passed 6 tests, the exact
  backend plan passed, path ownership passed 32 tests, and the backend planner suite
  passed 97 tests.
