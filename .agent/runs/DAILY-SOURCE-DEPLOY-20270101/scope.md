# Daily Source Deployment Boundary

- Formal Product Layer: P4 ops delivery tool.
- Layer Target: daily runtime source and version deployment.
- Module: `ops/daily-runtime`.
- Standard vs User-Specific: platform-generic daily development operations.
- Why Here: the daily runtime version planner owns the exact source revision shared by frontend build and runtime duties.
- Why Not Elsewhere: formal publication belongs to release tooling and production admission; product source, runtime environment files and business data must not compensate for daily deployment status.
- Blast Radius: daily mainline and branch source deployment planning, build identity, runtime refresh and runtime identity readback.
- Exclusions: formal release publication, production deployment, product semantics, database data and remote server mutation before this correction is integrated.

The owner ruling is that daily development deployment may use either an exact mainline source revision or an exact development-branch source revision without a formal release. Production deployment continues to require a completed formal release.

Current precondition: commit `3b1bc1b57` applied formal-publication proof to stable `VERSION` values inside the daily runtime version planner. That couples daily source deployment to release publication and blocks an exact mainline or branch revision whose tree is an unreleased child of the version line.

## Correction

`scripts/ops/daily_runtime_product_version.py` now resolves the declared `VERSION` from the exact requested source SHA without consulting formal publication reports, tags, registries, or releases. It still fails closed when the SHA is invalid or unavailable, or when the declared version is malformed.

The production release publisher and production promotion entries are unchanged. They remain the owners of formal release publication and production admission.

## Verification

- `make verify.daily.runtime.product_version.unit`: PASS, 17 tests.
- `make verify.daily.runtime.deployment_identity.unit`: PASS, 70 tests.
- `make ci.local.iteration`: PASS; all 5 affected targets exited zero with 485 tests, including the daily runtime product-version target, exact selection planner, owned-logic validation, workflow contract and agent ledger guard.
- Read-only daily release plan for target `0fccef437c3fb984f9eae8ab6b7d29d130c3e6e7` from deployed old SHA `9362d700c0b6424b79b226af778f80b783344296`: PASS. The plan contains exact sync, version preparation, frontend build, duty refresh/upgrade, served revision alignment, published-face convergence, entry verification and build-identity readback; it does not require `DAILY_PUBLICATION_COMPLETE_REQUIRED`.

No daily server mutation was performed before this candidate was integrated.
