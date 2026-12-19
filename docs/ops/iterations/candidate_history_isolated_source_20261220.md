# Isolated Candidate History Guard Compatibility

## Scope

- Layer: P4 release verification.
- Baseline main: `9a708919717b5b86e17344d263a9d3d017fe76f2`.
- Affected paths: the repository clean-history guard and its immutable
  candidate invocation.

## Observed failure

The immutable candidate clones only authoritative `main` into an isolated
source repository. Three exact oversized-blob exceptions remain live on another
public remediation branch, so the main-only clone cannot observe those refs and
incorrectly reports the entries as stale.

## Boundary

The authoritative public-ref scan remains unchanged and continues to enforce
exception liveness. The isolated source mode still scans all main ancestry,
content, secrets, personal data, customer boundaries and local hygiene; it only
stops treating authority outside the isolated clone as locally stale.

No remote branch is deleted, no exception is removed and no product behavior is
changed.

## Verification

- `make verify.repository.clean_history.unit`: the existing 18 guard tests and
  45 clean-history tests passed.
- `python3 scripts/release/test_release_candidate.py`: 23 tests passed.
- The previously failed isolated `v2.0.0-rc.1` source repository was replayed
  with the fixed guard and passed: 3 authorized oversized exceptions remained
  visible in its scan, with no stale-exception failure and no local hygiene
  findings.
