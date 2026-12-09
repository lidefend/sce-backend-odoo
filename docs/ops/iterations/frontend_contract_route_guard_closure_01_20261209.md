# Frontend Contract Route Guard Closure 01

## Identity

- Branch: `codex/backend-release-suite-postmerge-closeout`
- Baseline: `6219457531620a023655ac2517bd0723427c0328`
- Formal Product Layer: P4

## Failure

The exact-main scheduled release run `48312884629` failed in
`professional_quality_checks` at
`make verify.unified_page_contract.v2.web_architecture`.

The guard required retired product routes `/a/:actionId`,
`/f/:model/:id` and `/r/:model/:id`, plus `ContractFormRoute` router ingress.
The current product registers only `/p/:sceneKey` through
`ContractPageRoute`; collection and form rendering are selected from the
backend contract render kind. The failure is therefore a P4 verification defect,
not a product route defect.

## Required Result

- Verify `/p/:sceneKey`, `ContractPageRoute` and both contract render kinds.
- Reject reintroduction of legacy product routes and ContractFormRoute ingress.
- Add non-zero positive and negative regression tests for the guard.
- Run the locally executable release long chain before publishing the candidate.

## Current State

The guard now consumes the current single product ingress:

- require `path: '/p/:sceneKey'`, route name `page`, and
  `ContractPageRoute`;
- require the route to load the Scene Contract V2 and retain both
  `ActionView` and `ContractFormPage` render kinds;
- reject `/a`, `/f`, `/r`, wildcard `/s/:sceneKey`, and
  `ContractFormRoute` router ingress;
- run five non-zero regression tests covering current sources, every
  legacy-route token, missing Scene ingress, both render kinds, and legacy
  `ContractPageRoute` ingress.

The route/runtime matrix, guard inventory, CI path ownership, test inventory,
test summary, and complexity report were refreshed from owned sources.

The recurrence is recorded as `PIT-133`: when product routing converges, every
independent architecture verifier must move with it, and its retired-route
negative cases must remain executable.

## Local Long Chain

All locally executable release-chain segments were run before publication:

| Segment | Result |
| --- | --- |
| Guard unit and rule execution | PASS, 5 tests |
| Existing Contract Route Guard | PASS |
| CI path ownership | PASS, 32 tests |
| Guard inventory | PASS, 2 tests |
| `ci.professional.backend.shard-verify` | all remaining independent targets PASS |
| `ci.professional.backend.shard-reports` | PASS after generated-report refresh |
| `ci.professional.backend.shard-tests` | PASS |
| `verify.test.baseline` | PASS, 438 cases, 3 independent orders, quarantine 0 |
| `verify.ci.scheduled_gates` | PASS |
| Contract-profile isolated ORM | PASS, 18 tests |
| Business-role isolated ORM supplement | PASS, 85 tests |
| `ci.local.iteration` | PASS, 24 affected targets |
| `repository.clean_history.candidate` | PASS on exact candidate `2e6eac59293dcebb147538baea59c7988ef04e8e` |
| `ci.local.quick.full` | 7/8 shards passed; one shard was blocked only by the local unpublished recovery ref described below |

The local all-ref history scan also found immutable blob
`662ae944d4bd9ef94d8b925773a33ecccfca6040` at
`docs/audit/change-impact-verification/verification_mapping_matrix.json`.
That blob belongs only to the unpublished local recovery branch
`codex/recover-change-impact-verification-20261116`; commits
`09608dcec` and `117498896` are not ancestors of the candidate. The current
file is 247,243 bytes. No oversized-blob exception was added. The exact candidate
scan passed with `candidate_full_ancestry`, one root, no unreachable objects,
and the three existing exact oversized-blob exceptions. The remote
detached-checkout scan remains authoritative.

## Remaining Gates

- Commit and freeze the exact candidate.
- Publish through the governed PR path and require exact-head remote CI.
- Merge only after the exact-head required checks pass.
- Run `release.main_full` again on the new exact main and verify all five
  workflows and release-condition evidence.
- Deployment and target-environment user acceptance remain outside this batch.
