# Enterprise Initialization Route Error 01

## Reproduction

- Deployed source: `7c8ef60c1ceb567daaed2572fbf267785be616db`
- Product version: `1.0.0-rc.93`
- Tenant: `demo`
- Identity: `wutao`, uid `41`, company `1`
- `login`: PASS
- `system.init`: PASS
- `ui.contract.v2`: HTTP 200 for
  `entry.smart_construction_core.menu_sc_enterprise_initialization`
- The browser then renders the generic operation error instead of the
  enterprise-initialization list/form.

Evidence:

- `.runtime/user-operation-validation/enterprise-initialization-post-7c8ef60/report.json`
- `.runtime/user-operation-validation/enterprise-initialization-post-7c8ef60/failure.png`

## Current Scope

The failed route is
`/p/entry.smart_construction_core.menu_sc_enterprise_initialization`. The HUD
shows a successful normalized contract store, a `form` contract, no business
fields, retained native action rules, and `renderProfile=create`.

The contract's `default_get` source declares 80 model fields, none of which are
on this action-only native form. `resolveCreateDefaultGetRequest` treated the
resulting empty intersection as a hard error. No `api.data/default_get`
request was sent, and the generic error surface reported `N/A` because this was
a local exception rather than an API error.

The owning fix is generic: retain strict validation of the declared source, but
skip create-default hydration when the form has no applicable value fields.
Action-only forms must not be converted into a contract gap or a business field.

## Local Verification

- `verify.frontend.create_default_hydration.unit`: PASS, 55 cases.
- `verify.local.dev.enterprise_configuration.consumer.unit`: PASS, 16 tests.
- `ci.local.iteration`: PASS, 31 affected frontend, backend and governance
  targets; exact receipts recorded in the active run.

The diagnostic consumer now supports the existing HUD opt-in
(`ENTERPRISE_HUD=1`) and records the failed URL, semantic components, visible
status surface and HUD error metadata. This uses the product diagnostic
mechanism rather than inspecting frontend framework internals.

## Contract Boundary

The enterprise-initialization form legitimately has no value fields of its own.
Its product surface is composed from native atomic actions. The frontend must
consume that contract without adding a field-count precondition. A missing
attachment declaration means no attachment surface; a declared attachment
capability without its contract remains a contract inconsistency.
