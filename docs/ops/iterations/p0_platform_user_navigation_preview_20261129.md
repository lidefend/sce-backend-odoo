# P0 Platform User Navigation Preview

## Identity and boundary

- Base: `00471ea9c46660223cfc0be72039052fa80f2f8c`
- Branch: `fix/p0-platform-user-navigation-preview-20261129`
- Formal Product Layer: P0
- Layer Target: release-operator projection over the canonical `system.init` navigation authority
- Module: `smart_core`
- Standard vs user-specific: platform generic

The preview service runs `SystemInitHandler` inside an environment for the
selected active user and authorized company. It does not inspect native menus,
rebuild delivery navigation, or infer access. The existing handler remains the
only navigation authority.

## Responsibility declaration

| Item | Decision |
| --- | --- |
| Why here | `smart_core` owns `system.init`, effective delivery, release operator actions and platform-control authorization. |
| Why not elsewhere | A frontend or industry-layer copy would become a second navigation and permission authority. |
| Blast radius | One new platform-only read action and its release-operator surface declaration. |
| Exclusions | Frontend selector implementation, permission/ACL changes, menu writes, product-policy writes, migration and deployment. |

## Required gates

| Gate | State | Entry |
| --- | --- | --- |
| Exact identity | required | Git preflight |
| Focused contract | required | `verify.p0.user_navigation_preview.unit` |
| Focused ORM | required | `verify.p0.user_navigation_preview.orm` |
| Exact target-user tree | required | `verify.p0.user_navigation_preview.runtime` |
| Owning module baseline | required remote | `verify.smart_core.close_02.module_baseline` |
| Exact-head PR CI | required | protected PR required checks |

## Contract

Action: `release.operator.runtime_user_preview`

Accepted fields:

- `product_key`
- `login`
- `user_id`
- `company_id`

Readback: `runtime_user_preview`

The result contains the target user, company, role surface, product identity,
release summary, complete final navigation tree, flattened leaf paths and
node/leaf/action/scene counts. Invalid, inactive, cross-company, product-drift
and empty-navigation cases fail closed.

## Evidence

Local evidence:

- `verify.p0.user_navigation_preview.unit`: PASS, 23 tests.
- `verify.p0.user_navigation_preview.orm`: PASS, 7 isolated ORM tests.
- `verify.p0.user_navigation_preview.runtime`: PASS against `sc_dev_demo` for
  `wutao@construction.standard`, company 1.
- `ci.local.backend.iteration`: PASS on clean HEAD
  `0c8808d2a426dcd3dff2d50c687cca1ae19a6b90`, 28 total target results with
  195 newly executed tests and unaffected checks reused. Receipt:
  `.runtime/frontend-dev-validation/executions/20261128T203138Z-3090113-779568665/receipt.json`.
- `verify.test.coverage.registry`: PASS, 240 Odoo tag groups with the new
  `release_runtime_user_preview` group class-selected.

Exact runtime readback:

- Final navigation tree equals the direct target-user `system.init` tree:
  `true`.
- Nodes / leaves / action leaves / scene leaves: `197 / 134 / 133 / 132`.
- Release snapshot: `7`, version
  `17.0.0.189-product-configuration-surface-3041d94b7aa6`.
- Release page count: `143`; the final user surface is smaller because role,
  company and scene qualification still apply.
- Readback SHA256:
  `a7d920a6e2e16f082d87c1681b198498243df9226cf5ee2bc7a2032cd364746a`.

The complete `smart_core` owning-module baseline is registered for exact-head
remote CI and is not claimed as locally passed. The frontend user selector is a
separate follow-up batch after this producer enters main. No persistent database,
permission, ACL, record rule or product policy was written by this batch.

Rollback: revert the P0 commit; the new read-only action then disappears from the
release surface. No data rollback is required.
