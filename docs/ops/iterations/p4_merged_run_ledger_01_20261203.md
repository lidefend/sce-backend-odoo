# P4 merged-run ledger closeout

## Objective

Close the four P4 delivery loops merged into current main without changing
product or CI behavior.

## Merged batches

| PR | Source HEAD | Merge commit | Result |
|---|---|---|---|
| #1112 | `7c8f8462c90276e1c22614917c73a53f87bc4f2d` | `c3b87a3c6efb322008b7dc1b114180fdcb571f7b` | Published branch synchronization accepts exact 1..64 commit counts while preserving the extended-rewrite floor. |
| #1113 | `4fc09eba4873ac6be25bca5bd000c1310698795c` | `22b3d4cfe173edc51fe4fde80c204d03eca0342c` | Full-lane frontend performance prepares the managed acceptance environment before fixture and sampling. |
| #1114 | `f455062f87f433239742cd81b12f8d419b2f0637` | `298cf4831fa854498472531c7302999a3623fafa` | Disposable local.test PostgreSQL shared memory is raised to 256 MiB and the affected ORM closure passes. |
| #1115 | `c8dc9d31e59b9bc64bade61b9714ec453e460a2c` | `0d62cffb2e7ce145479f8edfdbd891e31ee46b46` | Pure P4 CI tooling uses the control-plane governance lane; runtime carriers retain backend closure. |

## Bookkeeping

- Mark each merged goal and run `completed`.
- Retain original evidence paths, source HEADs and check conclusions.
- Add exact PR and merge identities to each run and iteration record.
- Remove all four completed branch bindings from `.agent/active-runs.json`.

## Exclusions

No product, contract, permission, database, deployment, release or user
acceptance state is changed. Version release and user acceptance remain
unclaimed.

## Validation

- `verify.agent.ledger.unit`: 18 tests passed.
- `verify.baseline.iteration.execution.policy`: 22 tests passed.
- `make ci.local.iteration`: governance lane executed the ledger guard and
  passed with a non-zero test result.
- `make ci.delivery.freeze.prepare`: passed; no generated report changed.

## Mainline integration

PR #1116 merged source
`0d06d439e40f36aa1afee766dca160e6ce80d716` as squash commit
`f73ba9f185f96cb949c1cff96b84510d1d75a0a1`. The active-run bindings for all
four closed P4 batches and this terminal ledger batch are now removed.
