# PLATFORM-CAPABILITY-SEPARATION-01

## Scope

Baseline: `7e8add63e348c2eeb53b787a7248dc6effa7fd61`.

This batch removes platform administration and support declarations and identity
inference from the P1 industry product capability catalog. It keeps the existing
P0 `platform_duty_contract.py` and platform identity machinery as the sole
platform-capability authority. It does not change Odoo ACLs, deployment,
credentials or the separately deferred role-naming questions.

## Boundary decision

- Formal Product Layer: P0 platform kernel plus P1 industry standard product.
- Layer Target: product capability declaration, audience projection, handler
  source authority, guard/test contracts and frontend source annotation.
- Module: `smart_core` and `smart_construction_core`.
- Standard vs User-Specific: platform mechanism and industry standard only.
- Why Here: the duplicated platform/support rows currently live in P1 while P0
  already owns the platform duty and instance-identity contract.
- Why Not Elsewhere: P2/P3/P4 do not own either audience, and no ACL or runtime
  configuration change is needed to correct the source authority.
- Blast Radius: platform/industry capability catalog, its consumer intent,
  guards/tests and frontend ownership comments. Business workspace and
  configuration capabilities remain intact.

## Change

- The manifest, service, handler, tests and guard are now explicitly named as
  P1 industry artifacts instead of sharing a generic platform-facing name.
- P0 now owns `core/platform_capability_catalog.py` and
  `handlers/platform_capability_catalog.py`; the projection is derived from
  `platform_duty_contract.py` and has no dependency on P1.
- P0 platform/support facts live in
  `addons/smart_core/data/platform_capability_catalog_v1.json`.
- The old generic P1 artifacts were physically renamed:
  - `config/industry_product_configuration_capability_v1.json`
  - `addons/smart_construction_core/data/industry_product_configuration_capability_v1.json`
  - `services/industry_product_configuration_capability.py`
  - `handlers/industry_product_configuration_capability.py`
  - industry-specific tests and guard/doc names
- The incremental planner now ignores deleted test paths instead of trying to
  AST-parse renamed-away files. The P1/P0 new paths are mapped in
  `config/ci/path_ownership_v1.json` and the planner rule table.
- P1 manifest keeps only `business_full` and `business_config_admin`.
- P1 audience resolution no longer treats `smart_core.group_smart_core_admin`
  or `smart_construction_core.group_sc_super_admin` as platform identity.
- The industry handler now declares a P1-only source authority and excludes
  platform/support audiences.
- The P1 loader and catalog reject non-industry audiences and
  `platform.*` / `support.*` capability keys.
- The product capability guard now enforces P1-only ownership and verifies that
  the existing P0 platform duty/capability projection remains present.
- Frontend comments identify `product.configuration.capability.catalog` as P1
  and `platform_duty` as the independent P0 source.

## Exclusions

- `system_admin`, tenant bypass and group-menu naming decisions.
- Odoo ACL changes.
- A support-account implementation without an approved P0 identity contract.
- Deployment, credentials, persistent database writes and UI redesign.

## Validation

Passed:

- `make verify.platform.duty.contract.unit`: 35 tests, including the four
  frontend duty-action assertions.
- `make verify.industry_product_configuration.capability`: 24 tests and the P1 guard
  (`audiences=2`, `capabilities=19`).
- `make verify.frontend.product_capability_catalog.unit`: 30 cases.
- `make verify.industry_product_configuration.capability.guards`: 36 focused
  tests plus capability-provider and construction-handler split guards.
- `make verify.industry_product_configuration.capability.rename_recovery`: 348
  tests for planner, changed-test selection, path ownership and frontend
  incremental execution.
- `make audit.verification.lane_coverage.check`: PASS within the frozen surface.

- `make verify.changed_tests.orm`: 37 tests passed across five selected
  `smart_construction_core` ORM classes.
- `make verify.business_capability.authorization.orm`: 19 tests passed across
  `capability_registry`, `capability_verdict_projection` and the new
  `product_configuration_capability_boundary` tag.
- `make verify.test.coverage.registry`: 21 tests passed; 241 tag groups are
  inventoried, with the new boundary tag explicitly mapped to the governed
  authorization ORM lane.
- `make test.coverage.registry.export`: generated snapshot has 241 tag groups
  (5 gated, 101 on-demand, 135 unwired); review confirmed that the only changes
  are the new boundary group plus disposition/evidence reconciliation for the
  two existing tags selected by the same lane.
- `make ci.local.iteration`: exit `0`; all 22 affected frontend, backend and
  governance targets passed with non-zero test summaries.
- `git diff --check`: PASS.
- `make agent.run.resume`: `resolved`, `outside_scope=[]`, `blockers=[]`.

Environment recovery:

- Three unused, recreatable Compose networks were removed after endpoint and
  ownership checks. Docker network count moved from 32 to 29.
- `sc-daily-entry` and every network with attached containers were preserved.
- The subsequent isolated network, database template and ORM run succeeded.
- The final `ci.local.iteration` run cleared the former environment blocker and
  completed the full affected lane with exit `0`.

Logs are under
`.runtime/agent-runs/PLATFORM-CAPABILITY-SEPARATION-01/`.

## Status boundary

The batch-scoped source correction and local validation are complete. The
candidate remains uncommitted. Remote integration CI, PR publication, merge,
deployment and product acceptance were not performed.

## Mainline integration replay

- First governed replay targeted GitHub main
  `66ccf714ef6eb6ea7661616c9b47c1d84de1bb33`; the source commit was replayed
  as `f2dcb4ad7` and generated evidence was refreshed as `da57da65d`.
- `make ci.local.iteration` passed on that staged candidate with all 25 affected
  targets and the new ORM boundary lane.
- Mainline subsequently advanced to
  `d0d1c1951af42a8b4ad206809609d8dbf62684d1`, so the result above is retained
  as the prior-base evidence and the candidate must be replayed again before
  publication.
- The second governed replay produced `ad0284a05`. Its first full local
  iteration reached `verify.daily.permission_truth.capability.orm` and failed
  because `TestIntentSmoke.test_system_init_intent` hit the test HTTP client's
  12-second read timeout; the ORM process otherwise completed 95 tests with no
  assertion failure.
- A single bounded rerun of the same governed ORM entry on the unchanged HEAD
  passed all 95 tests. The failure is recorded as an environment-transient
  runtime timeout; the complete local iteration was then resumed for the final
  aggregate result.
- The resumed `make ci.local.iteration` then completed with exit `0`: 19
  affected targets executed and 6 unchanged target results were reused. The
  final receipt is
  `.runtime/frontend-dev-validation/executions/20261129T082620Z-1337168-629877523/receipt.json`.
- Final integrated candidate before metadata commit:
  `ad0284a05f92f9bdad0e51186a53abbca9284bfa`, based on GitHub main
  `d0d1c1951af42a8b4ad206809609d8dbf62684d1`.
- GitHub main then advanced to
  `b4cfb53a4c5ac408e416c6f160c0b64e3a6edff2`. The new commits change
  professional collaboration frontend code and generated evidence, with no
  overlap in the platform/industry capability inputs. The candidate was
  governed-replayed to `7562b9c9`; only task-focused checks are required on
  the new base.
- Focused validation on `7562b9c9` passed: platform duty 35 tests, industry
  capability 24, capability guards 36, rename recovery 348, frontend catalog
  30 cases, coverage registry 21, and capability authorization ORM 19. The
  37-test P1 identity runtime result was reused because its declared inputs
  were unchanged by the new mainline.

## Remote PR repair

- PR #1059 was published at `a69604a320bd70a9e2fdc30fb7ce3edc057c5230`
  against main `b4cfb53a4c5ac408e416c6f160c0b64e3a6edff2`.
- `professional_quality_checks` failed in `Run early static quality owners`.
  Local reproduction isolated the cause to
  `scripts/verify/registry.yaml`: `local_dev_capability_ids.py` was still
  recorded as `file-consumed` after being wired to the capability guards Make
  lane.
- `make guard.registry.seed` removed the stale disposition and
  `make verify.guard.registry` passed all 25 tests plus the full registry audit.

## Review follow-up

- `group_sc_super_admin` is explicitly defined as the industry super-admin
  group and implies `group_sc_cap_config_admin`, whose capability path includes
  `group_sc_cap_business_config_admin`. Mapping it to the P1
  `business_config_admin` audience is therefore consistent with its industry
  role, while the catalog promotion still grants the inherited
  `business_full` projection.
- The platform catalog handler test now instantiates the Handler directly and
  covers four authorization paths: verified platform control admin allowed;
  platform Group on a tenant instance denied; tenant configuration admin
  denied; unresolved platform audience denied.
