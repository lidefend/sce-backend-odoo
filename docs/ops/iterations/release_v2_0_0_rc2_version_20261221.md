# v2.0.0-rc.2 Release Identity Preparation

## Scope

- Layer: P4 formal release identity.
- Baseline main: `0e3a4f5c16f87dfee3b41788ed4725262aec0c0b`.
- Owned release files: `VERSION`, the current `system.init` product-version
  observation, and the version comparison test fixture.

## Reason

The published previous release identity cannot be reused for the current
qualified main. This batch advances only the formal release identity to the
planned next candidate.

The version comparison test advances to the next compatible prerelease value
so the current release declaration remains unique in `VERSION` and the single
registered current runtime observation.

## Verification boundary

Local verification covers the version identity and the release candidate,
publication and scanning contracts affected by `VERSION`. This batch does not
build or publish images, create tags or GitHub Releases, or deploy.

The historical RC.1 preparation note also stops naming the next candidate
version as a fixture literal. At this release identity, that former fixture
value is now the current formal version; the version guard correctly requires
it to appear only in `VERSION` and the registered runtime observation.

## Local verification

- `make verify.product.release.version`: passed.
  - `test_product_release.py`: 17 tests.
  - `test_product_release_version_guard.py`: 4 tests.
  - `product_release_version_guard.py`: PASS, one current declaration and one
    matching derived observation.
  - `test_customer_package_preflight.py`: 10 tests.
- `python3 scripts/release/test_release_candidate.py`: 23 tests passed.
- `python3 scripts/release/test_release_publication.py`: 32 tests passed.
- `python3 scripts/release/test_candidate_scan_contract.py`: 10 tests passed.

## External effects

This change does not push images, create tags or GitHub Releases, publish a
candidate, or deploy a production environment.
