# Candidate Build Isolated Hygiene Propagation

## Scope

- Layer: P4 release verification.
- Baseline main: `bb050a904fcb7367313d2b24505abf7b61dc96c5`.
- Affected paths: candidate orchestrator and the release-hygiene Make entry.

## Observed failure

The candidate orchestrator's direct isolated-source history check passed, but the
build target invoked the generic release-hygiene prerequisite without the
isolated marker. The main-only source clone failed on stale exceptions that
remain live on another public branch.

## Fix boundary

The orchestrator passes an explicit Make variable to the build target. The
generic release-hygiene entry uses the existing isolated-source guard mode only
when that exact marker is `1`; all other calls retain authoritative public-ref
exception liveness.

No historical branch is deleted, no exception is removed, and no product
behavior or publication/deployment authority changes.

## Verification

- `make verify.repository.clean_history.unit`: 18 guard tests and 45
  clean-history tests passed.
- `python3 scripts/release/test_release_candidate.py`: 23 tests passed.
- The release-candidate test now requires both the isolated source argument and
  the explicit `RELEASE_SOURCE_ISOLATED=1` build handoff.
