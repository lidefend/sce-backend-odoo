# Daily Deployment RC Version

## Identity and boundary

- Base: `73329c3f14a40a78ee767786f836739d5829d4ed`
- Branch: `feature/daily-deployment-rc-version-20261129`
- Formal Product Layer: P4 for allocation and deployment; P0 for runtime identity consumption
- Module: daily ops tooling, `smart_core` runtime identity, product shell
- Standard vs user-specific: platform generic daily development

The formal tracked `VERSION` identifies a release candidate and does not move
on every mainline deployment. Daily deployments therefore all displayed the
same formal RC, while the actual deployment identity moved through Git and
frontend build hashes. The product shell exposed both technical values in its
primary label.

## Responsibility declaration

| Item | Decision |
| --- | --- |
| Why here | The daily deployment lane owns runtime version allocation; runtime identity already consumes the declared value and the shell only renders it. |
| Why not elsewhere | Business modules must not generate versions, and the frontend must not infer them from Git state. The tracked formal `VERSION` is not rewritten by deployment. |
| Blast radius | Demo and platform-control duty environments, frontend build identity, runtime version API, and the shell footer label. |
| Exclusions | Production release policy, permissions, ACLs, record rules, business data and workflow semantics. |

## Behavior

Before the frontend build, the daily release allocates one RC for the exact
deployment SHA:

- no existing daily deployment version: next number after tracked `VERSION`;
- new deployment SHA: next number after the highest persisted daily RC;
- retry of the same SHA: reuse the same RC;
- partial write: repair both duties to the same selected RC;
- invalid base drift or ambiguous target versions: fail closed.

The selected value is written to both duty environments and the frontend build
environment. Containers publish it through `SC_PRODUCT_VERSION`; the frontend
build records it in `build-info.json`; the deploy receipt and build identity
verifier require demo, platform control and frontend build to agree.

The product shell now displays `版本 RC N`. Exact Git and build fingerprints
remain available only in the copied diagnostic identity text.

## Required gates

| Gate | State | Entry |
| --- | --- | --- |
| Version allocation unit | required | `verify.daily.runtime.product_version.unit` |
| Duty stack behavior | required | `verify.daily.runtime.database.duty` |
| Deployment identity | required | `verify.daily.runtime.deployment_identity.unit` |
| Frontend identity | required | `verify.frontend.runtime_identity.unit` |
| Runtime API identity | required | `verify.platform.runtime_identity.unit` |
| Incremental local iteration | required | `make ci.local.iteration` |
| Exact-head PR CI | required | protected PR required checks |

## Evidence

- `verify.daily.runtime.product_version.unit`: PASS, 5 tests.
- `verify.daily.runtime.database.duty`: PASS, 267 tests.
- `verify.daily.runtime.deployment_identity.unit`: PASS, 57 tests.
- `verify.frontend.runtime_identity.unit`: PASS, 19 assertions.
- `verify.platform.runtime_identity.unit`: PASS, 2 tests.
- `make ci.local.iteration`: PASS, 26 affected frontend and governance targets.
  Receipt:
  `.runtime/frontend-dev-validation/executions/20261128T215727Z-3838134-326321815/receipt.json`.
- `verify.frontend.typecheck.strict`: PASS.

The formal `VERSION` file remains unchanged by daily deployment. The first
candidate carrying this mechanism will allocate `1.0.0-rc.21`; subsequent new
daily deployment revisions advance the number, while retries of the same SHA
reuse it.
