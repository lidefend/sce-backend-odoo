# Scene Business Fact Projection 01

## Batch identity

- Goal: `SCENE-BUSINESS-FACT-PROJECTION-01-20261207`
- Branch: `fix/scene-business-fact-projection-20261207`
- Baseline: `5f0afba994b6ce26c277ddf6350abe2e88651091`
- Formal Product Layer: P1
- Layer Target: construction product scene entry projection
- Modules: `smart_construction_core`, `smart_construction_scene`
- Standard vs User-Specific: standard construction product

## Architectural finding

There are three separate responsibilities:

1. Business surface organization groups released pages into business handling
   surfaces.
2. Native delivery decides the executable menu, action, model, view, ACL and
   record rule.
3. Scene composition adds value only when a page really combines blocks,
   providers, sub-scenes or workflow steps.

The previous candidate tried to keep the Scene layer but project every ordinary
page through a new `config/product_scene_entry_bindings_v1.json`. That file was
still a second editable mapping authority. It has been removed.

## Failure

`finance.payment_requests` stored a retired menu and its own list profile,
data sources, filters and action configuration. The active native entry is
`menu_sc_user_payment_apply` backed by
`action_payment_request_user_payment_apply`. The finance administrator could
load the scene identity but the stale Scene copy was rejected by the native
menu permission gate.

## Correction boundary

- `product_menu_source` is the only authority for explicit scene-entry
  declarations.
- Ordinary list/form pages use `smart_core` request-time native-delegate Scene
  shells and have no persistent Scene row or version.
- Persistent Scene data is limited to genuine compositions.
- Scene code/data do not maintain menu, action, model, view, field, filter, ACL,
  group or route facts.
- `finance.payment_requests`, `projects.list`, `material.inbound` and
  `enterprise.setup` are native pages, not default Scene compositions.

## Runtime chain

```text
User clicks
  -> native menu/action authorization
  -> native-delegate Scene identity
  -> native action/model/view contract
  -> Contract V2
  -> frontend rendering
```

Designed scenes are a separate branch and are used only where an actual
composition exists.

## Closure corrections

The first full local iteration exposed three additional mismatches between the
new boundary and existing consumers:

1. Capability access resolved native menu/action groups through the caller
   environment instead of the target principal. The capability consumer now
   evaluates `MenuFactService` under `user.with_user(user).env`.
2. Capability entry targets still named retired persistent Scenes for ordinary
   pages. They now resolve current native menu/action facts and expose the
   native-delegate Scene identity while preserving the compatibility mapping
   only for retained compositions.
3. Enterprise initialization diagnosis, material form admission and project
   dashboard admission still assumed persistent Scene metadata. They now derive
   their handling source and identity from the installed native action, menu and
   view facts.
4. `my_work.workspace` still duplicated the native my-work page as a persistent
   Scene identity and version. That duplicate was removed; My Work now follows
   the native action/menu delivery path.
5. The remote backend selector did not yet map every changed Scene runtime input.
   Its independent-audit declarations now cover the projection, provider,
   deleted asset and enterprise-readiness paths, and the planner regression no
   longer relies on a removed test-file reader.
6. The capability matrix still looked only at designed Scene declarations. It
   now merges actionless native capability targets, preserving the project
   dashboard entry in the matrix while continuing to evaluate native Menu and
   target Action authority independently.

No ordinary list or form page was restored as persistent Scene data.

## Final product ownership

`ARCH-DECISION-012` permanently freezes physical Core-to-Scene migration.

- `smart_construction_core` is the complete construction industry product:
  business models, state machines, native View/Action/Menu/ACL, product
  configuration, business capabilities, enterprise/default roles, product
  catalog, default data, Scene declarations and product entry organization.
- `smart_construction_scene` is the Scene runtime access and extension adapter:
  it registers scene access, composes existing industry handling capabilities
  and supplies workspace integration.
- `smart_core` remains the generic mechanism layer.

Scene is not a second product. Core-to-Scene model, ACL, XMLID, default-data and
database migrations are not planned.

## Exclusions

- No Odoo permission executor change.
- No Contract V2 schema or frontend source change.
- No production or persistent business-data migration.
- No new default page orchestration.
- No physical Core-to-Scene module migration.

## State

- Batch: completed.
- Mainline: integrated by PR [#1156](https://github.com/lidefend/sce-backend-odoo/pull/1156).
  Exact candidate `6145511dad32d694f2ed92d39262180d0efc3b59` was
  squash-merged against base `5f0afba994b6ce26c277ddf6350abe2e88651091`
  as `09057c71b1d991bf13957ad83e3d047a961957a9` at
  `2026-12-07T15:09:45Z`. The local main branch was fast-forwarded through
  `make main.sync`.
- Deployment: completed on the daily runtime through
  `make daily.runtime.main.release`. The server advanced from
  `5f0afba994b6ce26c277ddf6350abe2e88651091` to
  `078a2eb1b5a05f7f245acb766f371979a37d58e6`; the served product version is
  `1.0.0-rc.53` and the declared frontend build is
  `d44cc00dca6b4b42eaf69709c6270a146e6c10c67cd650e171e7b7dfab4724d5`.
  All three declared duties (`demo`, `platform_control`,
  `customer_tenant_practice`) were refreshed and upgraded.
- User acceptance: not run; the real finance-administrator business journey
  after this deployment remains to be executed.
- Persistent cleanup: existing non-composition Scene rows still require a
  separately reviewed migration plan and authoritative database readback.

## Validation

- `make verify.daily.permission_truth.capability.orm`: PASS, 104 tests.
- `make verify.admin_close_01.scene.module_baseline`: PASS, 31 tests.
- `make ci.local.iteration`: PASS; final affected set executed six targets and
  reused all unaffected receipts.
- `make verify.audit.p1_core_scene_ownership`: PASS; current ownership audit
  records 1,723 files, 482 models, 4,388 data rows and 619 dependency edges.
- `make ci.delivery.freeze.prepare`: PASS; generated evidence and cross-layer
  guards are current.
- `make verify.ci.workflow.contract`: PASS after precise backend mapping repair.
- Exact-head required GitHub checks: `public_guard`, `frontend_release_gate`,
  `professional_quality_gate` and `merge_policy_gate` all succeeded on
  `6145511dad32d694f2ed92d39262180d0efc3b59`.
- `make daily.runtime.main.release`: PASS; all eleven release steps succeeded,
  the server repository is clean at `078a2eb1b5a05f7f245acb766f371979a37d58e6`
  and `origin/main` matches that SHA.
- The three routes `/t/demo`, `/t/practice` and `/platform-admin` all return the
  deployed source revision and frontend build identity above.
- Each upgraded duty produced a verified `pg_restore`-readable recovery point
  before migration: platform control 4,155 restore entries, demo 22,951 and
  practice 23,162.
- The refreshed demo published face is
  `daily-navigation-preview-078a2eb1b5a0` (snapshot 24), with 142 effective and
  released pages across 147 gated navigation nodes.
