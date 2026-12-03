# P4 execution efficiency

## Objective

Reduce avoidable CI and local delivery latency without reducing backend test
coverage or accepting stale evidence.

## Scope

- Backend shard planning uses measured module durations as its baseline and
  prefers authenticated historical durations when available. A module that is
  itself longer than the practical shard target is split at exact active test
  class boundaries.
- `pr.push` reuses a verified iteration receipt only when the current clean
  runtime tree, changed paths, targets and target logs all match.
- Governed worktree creation passes the primary worktree ENV_FILE by absolute
  path when the linked worktree has no local environment file.

## Exclusions

Product behavior, contracts, permissions, test assertions, performance budgets,
database contents, deployment and user acceptance.

## Validation

- Backend planner: 74 tests passed.
- Run `47074576214` exposed module-level shard times of
  `20m34s / 7m52s / 6m31s / 3m09s`. Receipt-level durations were
  `smart_construction_core=1115s` and `smart_core=344s`; the other modules
  totaled 270s and 60s. Module-only LPT therefore could not improve the
  1115s critical path.
- Runtime weights are rebound to those receipt durations. The exact full plan
  now splits `smart_construction_core` into four mutually exclusive active
  test-class selectors. Its 212 active classes and 1926 directly declared test
  methods are each assigned exactly once; the 205 classes observed in the
  previous real execution are all covered, with seven additional declared
  classes allowed to resolve to zero runtime tests.
- Estimated shard task loads before fixed job overhead are
  `344 / 549 / 339 / 557s`. The measured fixed overhead is roughly 120s per
  shard, so the expected next-run ceiling is about 11 minutes rather than
  20 minutes. The next exact-head run is the calibration sample; estimates are
  not presented as measured savings.
- Segment receipts carry their unique execution ID and independent database,
  log and runtime evidence. Final verification rejects a missing, duplicate,
  extra or non-exact segment selector.
- `verify.ci.workflow.contract` passed the composed planner, changed-coverage,
  receipt and dispatch suites, including 74 planner tests, 82 receipt tests,
  33 changed-coverage tests and 34 dispatch/workflow tests.
- `verify.ci.main_full_release.unit` passed six end-to-end fixture tests. It
  binds every receipt to its frozen task and rejects a segmented receipt that
  substitutes the whole-module selector.
- `verify.github_actions.security` passed 18 tests plus the workflow policy scan.
- Frontend incremental planner: 338 tests passed through
  `verify.frontend.dev.incremental.unit`.
- Push preflight: 9 tests passed; clean-HEAD receipt reuse precedes the normal
  iteration fallback.
- Worktree preparation: 9 tests passed; the primary absolute `ENV_FILE` is
  passed into linked-worktree preparation.
- `make ci.local.iteration` on clean HEAD `71abb130ce6031fb78b24963486f3c43c09f1dd6`
  passed 8 affected targets and produced receipt
  `.runtime/frontend-dev-validation/executions/20261203T102340Z-4048006-900801875/receipt.json`.

The heavy module is no longer an indivisible execution unit, but this batch does
not remove or relabel any test. It preserves the complete module and dependency
scope while allowing the four existing shard jobs to consume disjoint exact
test-class selections. PIT-079 records the module-level scheduling limit.


## Exact-head CI recovery (PIT-080)

Run `47086872609` for `c91c7e44e98736080652d1c05b788b237e2537a5`
finished failed. Shards 1, 2 and 3 rejected the new partition database namespace
before the affected ORM executions. The independent professional check
failed two coverage-registry fixture cases because the extracted shell fragment
now consumes `task_test_tags`, which the fixture had not initialized.

The P4 recovery accepts only the owning module's canonical `__part_N` execution
suffix and optional single `_retry1`, retaining exact run/attempt/shard, suite,
non-demo environment, module namespace and 63-character database constraints.
Industry partitions still take the fresh-installation path. The coverage fixture
explicitly initializes full-suite mode and empty partition selectors. A regression
executes the actual YAML loop and passes its generated database into the actual
preparation identity guard; malformed and cross-module names remain rejected.
No product source, test coverage, persistent database or deployment is changed.

Local recovery evidence (original HEAD plus declared repair diff):
- `make verify.test.dependency_baseline.unit verify.test.coverage.registry`: 15 + 21 tests passed;
  `.runtime/p4-shard-recovery-targeted.log`.
- `make verify.ci.workflow.contract`: passed, including 34 dispatch tests;
  `.runtime/p4-shard-recovery-workflow.log`.
- `make ci.local.iteration`: six affected targets passed;
  `.runtime/frontend-dev-validation/executions/20261203T104449Z-42624-265802209/receipt.json`.

Remote integration remains pending for the replacement clean candidate. Prior
local and remote results do not establish its integration or release qualification.
Next: freeze and independently review the repair, publish through `make pr.push`,
then read exact-head required CI and measured shard times. Rollback is a code
revert; this recovery performs no persistent runtime or data migration.


## Isolated home-object contract fixture (PIT-081)

Candidate `f2d595a52c83423055f99d872a3da03876e33b96` fixed the
preparation namespace and coverage-registry fixture failures. Its run
`47089641430` passed professional tool checks, public/frontend checks, demo,
acceptance, and product shards 0/1/2. Product shard 3 ran part 2 with 471 passing
tests and part 3 with 493 tests, of which one failed. The failing assertion in
`TestHomeObjectsContract` assumed preexisting business records in its database;
the test owned no fixture. The coverage failure is downstream of the missing
successful part-3 receipt, not permission to omit that segment.

The test-only P4 repair creates its own project in TransactionCase.setUp and
asserts that exact project ID in both direct home rows and system-init facts.
All original model, route, title and authority assertions remain. Product source
is unchanged; tests no longer depend on demo data or another test's records.
Local validation uses `make verify.changed_tests.orm` and the existing isolated
worktree project `sc-local-test-b492f43c73cb`, non-demo synthetic database and
filestore namespace verified by local_test_runner. No persistent data migration
is required. The first attempt prepares a missing module template, then executes
only the two tests in TestHomeObjectsContract.

Evidence: `.runtime/p4-shard-recovery/shard3-job.log`,
`.runtime/p4-shard-recovery/coverage-job.log`, and
`.runtime/p4-shard-recovery/home-objects-orm.log`. Replacement integration remains
pending. A duplicate incremental wrapper was stopped before its ORM step to
avoid contending with the already-running targeted attempt; that interrupted
wrapper is not passing evidence.

The first local attempt executed both tests successfully but its receipt was
rejected (`source_unchanged=false`): run/iteration documentation was updated
while the test was active. This is an executor evidence error (PIT-019), not a
passing gate. Keep that receipt and rerun the exact two tests with all tracked
inputs stationary, reusing the now-prepared pristine template.

The stable-input retry passed both real ORM tests, with source, test-surface,
profile and image identity unchanged. Receipt:
`.runtime/test-baseline/1796295998852227587/receipt.json`; log:
`.runtime/p4-shard-recovery/home-objects-orm-stable.log`. It reused the pristine
module template and created a distinct disposable attempt database.

`make ci.local.iteration` then passed seven affected targets, including the
changed-test ORM gate, workflow contract and coverage registry. Receipt:
`.runtime/frontend-dev-validation/executions/20261203T110732Z-194786-294960279/receipt.json`.


## Exact-head integration and merge-reader recovery (PIT-082)

Candidate `5c94245ea0a62abef48f5b086e39843c5768b24d` passed all four required
workflows. The product backend shards completed in `7m26s / 10m22s / 6m18s /
11m07s`; the previous `20m34s` critical path is removed, while this run also
shows that the planned `344 / 549 / 339 / 557s` task estimates remain separate
from job overhead and must not be reported as end-to-end savings.

The first exact-head `make pr.merge.preflight` then failed with
`frozen plan identity/scope mismatch`. The remote plan correctly contained four
unique `smart_construction_core` execution tasks, but
`backend_iteration_lanes.py` still required each module name to appear only
once when reading the plan artifact. This was a validation-tool defect and did
not alter the successful remote test evidence.

The P4 repair validates unique `(module, execution)` tasks and each shard's
module membership, while retaining whole-module plan compatibility. The exact
regressions passed: 21 `verify.backend_iteration_lanes.unit` tests and 129
combined lane/planner/dispatch tests. `PIT-082` now requires execution-granularity
changes to update generation, workflow execution, coverage, receipts and merge
preflight consumers together.

`make ci.local.iteration` then selected and passed five affected governance
targets, including the new backend iteration-lane reader and the composed CI
workflow contract. Receipt:
`.runtime/frontend-dev-validation/executions/20261203T142522Z-1694876-495337532/receipt.json`.
