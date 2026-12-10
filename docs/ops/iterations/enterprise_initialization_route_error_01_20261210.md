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

## Backend Mechanism Review

The platform-native form is declared in
`addons/smart_construction_core/views/support/enterprise_initialization_views.xml`.
It contains four native groups and fifteen native action buttons, with no value
field nodes. The action is a native `ir.actions.act_window` on `res.company`.

The contract chain is:

1. `UiContractV2Handler._handle_scene_contract()` resolves the Scene target and
   re-enters the native contract path.
2. `_dispatch_native_surface_source()` resolves the native Action through the
   existing `ActionDispatcher`.
3. `_enrich_native_form_composition()` projects the native form through
   `build_native_form_structure_contract()`. Its slots, groups, fields and
   ownership are derived from the actual native container tree.
4. `_ui_contract_data_source()` publishes form create data through
   `api.data/default_get`. It is a model data source, not a requirement that the
   action-only view owns those fields.
5. `_inject_collaboration_contract()` adds chatter, follower, timeline and
   optional attachment capabilities from native model/field and upload policy
   facts.

The timeline previously advertised the attachment scope unconditionally, even
when attachment capability was disabled. The backend now derives scopes from
enabled capabilities, and the frontend decoder rejects an attachment scope if
the attachment contract is absent. Thus absence remains valid when attachment
is not declared, while a contradictory declaration fails closed.

Additional local evidence:

- `verify.node_component_validation.unit`: PASS, 277 tests across the backend
  contract boundary checks.
- `verify.frontend.contract_v2_runtime_policy.unit`: PASS, 48 declared cases.
- `ci.local.iteration` after the backend scope repair: PASS, affected product
  fact closure ORM gate reported one non-zero test.
- `verify.unified_page_contract.v2.assembler`: PASS after bumping the assembled
  cache version to `v214` and re-pinning its 63-test input fingerprint.
- The exact-head PR run exposed an environment defect: GitHub's
  `ubuntu-latest` had advanced to 26.04, while the pinned Playwright release does
  not support that image. The release lane is now pinned to GitHub-hosted
  `ubuntu-24.04`, with workflow security and delivery-hardening guards updated.

## Follow-up: recordless native action buttons

After the route fix was deployed, the zero-field page opened successfully and
the backend contract reported all fifteen atomic actions as authorized,
enabled and not disabled. The rendered buttons were nevertheless disabled.

The frontend execution-shape resolver treated every `type=action` button like
a record mutation and therefore required a persisted source record. That is
not Odoo's action-button semantics: the action is a navigation declaration and
does not require the source form to have a record. The contract adapter also
resolved a target Scene only for `kind=open`, even though native
`type=action` buttons carry an action reference in exactly the same way.

The owning repair remains in P0 frontend contract consumption:

- distinguish record mutations from recordless native navigation actions;
- resolve the exact action reference in the P0 contract producer using the
  effective Scene registry;
- carry the resolved Scene `entry_target` into the execution plan;
- keep an unresolved action reference disabled and non-executable.

No model, menu, ACL, Scene data, or business record was added. The real journey
must prove that representative atomic entries open their actual contracts after
the exact candidate is merged and deployed.

### Contract target verification layers

Two deployment-time discoveries exposed a verification design defect: mocked
unit tests proved the resolver algorithm, but did not prove that installed facts
produced executable targets in Contract V2.

The affected owned-logic checks now have three distinct responsibilities:

1. **Mechanism unit**: exact action identity wins; a unique model/view mapping
   is accepted; ambiguous candidates fail closed.
2. **Real ORM reconciliation**: the sole
   `verify.product.fact_closure.orm` test projects the installed initialization
   Action/Menu/View facts through Contract V2. Every native action button must
   be present with its matching Action identity plus a valid Scene
   `entry_target`, or a valid server Action execution identity.
3. **Deployed user journey**: buttons are enabled and representative entries
   actually navigate and render their product pages.

This does not revalidate Odoo's native menu, Action, ACL or ORM mechanisms. It
validates the repository-owned transformation from effective facts to the
delivered contract before deployment.

### Native action capability classification

The final contract now distinguishes native execution capabilities instead of
using the visual button or a universal record precondition:

| Native declaration | Contract execution scope | Runtime target |
| --- | --- | --- |
| `type=action` resolving to an act-window action | `navigation` | exact Scene `entry_target` |
| `type=action` resolving to `ir.actions.server` | `context` | native `server_action_id`; no source record is fabricated |
| object method button | `record` | native model method on the persisted source record |
| collection object action | `recordset` | every selected record, re-authorized per record |

The P0 producer resolves the native action reference and publishes the execution
identity. The frontend dispatches solely from `executionScope` and the declared
target. `execute_button` accepts a recordless request only for a contract rule
that declares `context`; record, recordset, and navigation requests cannot use
that path.
