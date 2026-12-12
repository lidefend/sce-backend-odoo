# Scheduled frontend release CI

Baseline `e99577ea796e2bb140990926c0d6818812c083e6`. GitHub scheduled run 48749476709 failed on `b34affe4a33adc3d033cb6244e51cb190c2fdac4`. P4 owns the release audit and workflow wiring.

| Responsibility | Scope | Status |
| --- | --- | --- |
| local_targeted | L1 release tool tests, navigation test, and hosted evidence replay | Required |
| remote_integration | Four required GitHub checks on the exact PR head and main base | Required |
| scheduled_release | Full scheduled release chain on integrated main | Pending |
| Product ORM and deployment | CI tooling scope | Excluded |

Revert the PR to restore the previous release verifier.

The navigation test failed while executing an untranspiled click handler. Main
already includes the TypeScript transpilation from #1234, and the navigation
test passes on the baseline above. That failure prevented the authoritative
release command from producing its browser and role-projection reports.

The performance producer qualified seven scenarios against the same-run Base
control and retained the absolute-budget failure. The release audit rejected
that absolute result. The audit now replays the existing Node decision from
the original attempts and the control report using the workflow's control SHA
and session, and checks the result against the reported decision. The saved
scheduled evidence replay passed all seven scenarios and retained the absolute
failure. Unit tests exercise missing or mismatched inputs, a changed decision,
and a relative regression.

The first incremental run completed its six checks but invalidated its receipt
when the generated report changed during execution (PIT-057). The affected
checks run again against the stable candidate.

The full release unit target progressed past navigation and exposed a stale
relation attachment guard (PIT-017). The guard now checks the selected options
projection, the readonly and upload permission conditions, and the permission
recheck at dispatch. The focused guard passed 15 tests.

The incremental planner rejected the guard because only its test file was
mapped (PIT-088). The guard, its tests, and each of the three checked components
now select the same offline verification target.

Independent review reproduced a false pass when the aggregate kept the first
batch after a definitive second-attempt failure. It also reproduced a pass
for a failed raw probe with intact timings and a missing measurement decision.
The audit now requires both batches to contribute to a qualified retry and
requires explicit, reproducible absolute-budget evidence for a single failed
probe. The archived scheduled run still passes the seven-scenario replay.
