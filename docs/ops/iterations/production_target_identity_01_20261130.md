# Production Target Identity 01

## Batch identity

- Goal: `PRODUCTION-TARGET-IDENTITY-01-20261130`
- Branch: `release/deployment-architecture-01-20261130`
- Baseline: `2e54a330e6570e4b3f5a72c726e8a4f0c5cc0487`
- Formal Product Layer: P4 operations delivery tool
- Layer Target: production Compose and database target identity contracts
- Reason: remove single-database production assumptions before implementing tenant routing and lifecycle tools
- Why not elsewhere: host and Odoo business semantics are unchanged
- Blast radius: admission checks, Compose environment names, contract tests and deployment documents; no runtime write

## Planned outcome

Production target identity will distinguish:

- platform control database;
- tenant business database;
- tenant-local effective release database;
- deployment role and stable tenant identity.

`sc_production` remains available as the first formal tenant compatibility target.
New targets use `sc_tenant_<code>_prod`.

## State boundaries

- Batch: local implementation verified with one discovered first-release blocker
- Mainline: not integrated
- Deployment: not changed
- User acceptance: not applicable

## Results

| Entry | Result | Scope |
|---|---|---|
| `make verify.production.target_identity` | PASS, 97 tests | tenant/control target identity, Compose admission and cleanup compensation |
| `make verify.deployment.architecture.contract` | PASS, 13 tests | topology and updated P0 gap matrix |
| `make ci.local.iteration` | PASS, 6 governance targets | affected-path planning and registered checks |
| `make verify.docs.links` | PASS, 5 tests | bilingual release contract links |
| `make verify.production.release_contract` | BLOCKED | Existing production suite stops at DEP-016 |

The full production release contract suite now has no failure caused by this
batch. Its remaining failure is the real P0 gap `DEP-016`: when a production
release snapshot is missing, the current effective-delivery service records a
fail-closed gate but does not itself prove that navigation and actions are
withheld. That requires a separate platform-runtime behavior batch.

## Next exact step

Close `DEP-016` in the platform runtime, then continue with multi-tenant route
generation and namespace enrollment.
