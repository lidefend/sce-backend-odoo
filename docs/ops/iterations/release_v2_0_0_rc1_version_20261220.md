# v2.0.0-rc.1 Release Identity Preparation

## Scope

- Layer: P4 formal release identity.
- Baseline main: `130f3cd425633ce58d55258c72232217822a3efa`.
- Owned release files: `VERSION`, the current `system.init` product-version
  observation, and the version comparison test fixture.

## Reason

The formal release line is declared as `v2.0.0` in
`docs/ops/versioning.md`. The prior `1.0.0-rc.20` version is already tagged
and released from an older commit and cannot be reused for current main.

The version comparison test now uses the next compatible prerelease value as
its fixture so the current release declaration appears only in `VERSION` and
the single registered current runtime observation.

## Verification boundary

The broad `verify.production.release_contract` entrypoint also runs four
pre-existing static assertions in `test_production_release_contract.py` against
workflow and Makefile text unchanged by this batch. Those historical process
assertions are outside this version-identity scope and are not expanded or
relaxed here.

## Local verification

- `make verify.product.release.version`: passed; the current release
  declaration is unique and matches the single derived `system.init`
  observation.
- `python3 scripts/release/test_release_candidate.py`: 23 tests passed.
- `python3 scripts/release/test_release_publication.py`: 32 tests passed.
- `python3 scripts/release/test_candidate_scan_contract.py`: 10 tests passed.

## External effects

This change does not push images, create tags, publish a GitHub release or
deploy a production environment.
