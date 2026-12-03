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
